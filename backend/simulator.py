"""Live cricket match simulator daemon + immediate admin ball trigger."""

import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Optional

from ai_service import generate_ball_commentary
from config import (
    AUTO_SIMULATE,
    DEMO_MATCH_ID,
    SIMULATOR_INTERVAL_SECONDS,
    TEAM_A,
    TEAM_B,
)
from cricket import (
    bucket_for_runs,
    compute_match_snapshot,
    score_prediction,
    serialize_ball_row,
)
from db import get_conn, get_leaderboard, utc_now_iso
from ws_hub import hub

logger = logging.getLogger(__name__)

_match_locks: Dict[str, threading.Lock] = {}
_match_locks_guard = threading.Lock()
_commentary_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ai-comm")
_simulator_started = False
_simulator_start_lock = threading.Lock()
_stop_event = threading.Event()


def _get_match_lock(match_id: str) -> threading.Lock:
    with _match_locks_guard:
        if match_id not in _match_locks:
            _match_locks[match_id] = threading.Lock()
        return _match_locks[match_id]


def _pick_players(innings: int, over_num: int, wickets: int):
    batting_team = TEAM_A if innings == 1 else TEAM_B
    bowling_team = TEAM_B if innings == 1 else TEAM_A

    batters = batting_team["players"]
    bowlers = bowling_team["bowlers"]

    # Rotate striker between current active pair cleanly
    striker_idx = min(wickets, len(batters) - 1)
    non_striker_idx = min(wickets + 1, len(batters) - 1)
    if random.random() < 0.45 and non_striker_idx != striker_idx:
        batter = batters[non_striker_idx]
    else:
        batter = batters[striker_idx]

    bowler = bowlers[(over_num - 1) % len(bowlers)]
    return batter, bowler


def _generate_delivery_outcome() -> Dict[str, Any]:
    """Generate a realistic T20 ball outcome."""
    roll = random.random()
    if roll < 0.055:
        wicket_type = random.choice(["caught", "bowled", "lbw", "caught behind", "run out"])
        return {
            "runs_off_bat": 0,
            "extra_runs": 0,
            "total_runs": 0,
            "extra_type": None,
            "is_legal": 1,
            "is_wicket": 1,
            "wicket_type": wicket_type,
        }
    if roll < 0.115:
        extra_runs = 1 if random.random() < 0.85 else 2
        return {
            "runs_off_bat": 0,
            "extra_runs": extra_runs,
            "total_runs": extra_runs,
            "extra_type": "wide",
            "is_legal": 0,
            "is_wicket": 0,
            "wicket_type": None,
        }
    if roll < 0.145:
        bat_runs = random.choice([0, 1, 4, 6]) if random.random() < 0.45 else 0
        return {
            "runs_off_bat": bat_runs,
            "extra_runs": 1,
            "total_runs": bat_runs + 1,
            "extra_type": "no-ball",
            "is_legal": 0,
            "is_wicket": 0,
            "wicket_type": None,
        }
    if roll < 0.17:
        extra_type = random.choice(["leg-bye", "bye"])
        extra_runs = random.choice([1, 2])
        return {
            "runs_off_bat": 0,
            "extra_runs": extra_runs,
            "total_runs": extra_runs,
            "extra_type": extra_type,
            "is_legal": 1,
            "is_wicket": 0,
            "wicket_type": None,
        }

    # Normal legal delivery off the bat
    runs_off_bat = random.choices([0, 1, 2, 3, 4, 6], weights=[28, 34, 13, 2, 15, 8], k=1)[0]
    return {
        "runs_off_bat": runs_off_bat,
        "extra_runs": 0,
        "total_runs": runs_off_bat,
        "extra_type": None,
        "is_legal": 1,
        "is_wicket": 0,
        "wicket_type": None,
    }


def _bank_predictions_for_new_cycle(conn, match_id: str) -> None:
    """Move completed cycle prediction totals into leaderboard_banked so new cycle allows fresh predictions."""
    rows = conn.execute(
        """
        SELECT
            user_id,
            SUM(points) AS points,
            SUM(CASE WHEN scored = 1 AND points = 10 THEN 1 ELSE 0 END) AS exact_hits,
            SUM(CASE WHEN scored = 1 AND points = 3 THEN 1 ELSE 0 END) AS adjacent_hits,
            COUNT(*) AS predictions_count
        FROM predictions
        WHERE match_id = ?
        GROUP BY user_id
        """,
        (match_id,),
    ).fetchall()

    for r in rows:
        conn.execute(
            """
            INSERT INTO leaderboard_banked (
                match_id, user_id, points, exact_hits, adjacent_hits, predictions_count
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(match_id, user_id) DO UPDATE SET
                points = leaderboard_banked.points + excluded.points,
                exact_hits = leaderboard_banked.exact_hits + excluded.exact_hits,
                adjacent_hits = leaderboard_banked.adjacent_hits + excluded.adjacent_hits,
                predictions_count = leaderboard_banked.predictions_count + excluded.predictions_count
            """,
            (
                match_id,
                int(r["user_id"]),
                int(r["points"]),
                int(r["exact_hits"]),
                int(r["adjacent_hits"]),
                int(r["predictions_count"]),
            ),
        )

    conn.execute("DELETE FROM predictions WHERE match_id = ?", (match_id,))


def _score_completed_over(conn, match_id: str, cycle: int, innings: int, over_num: int) -> int:
    """Auto-score all unscored predictions for a completed over. Returns count scored."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(total_runs), 0) AS over_runs
        FROM balls
        WHERE match_id = ? AND cycle = ? AND innings = ? AND over_num = ?
        """,
        (match_id, cycle, innings, over_num),
    ).fetchone()
    actual_runs = int(row["over_runs"])
    actual_bucket = bucket_for_runs(actual_runs)

    preds = conn.execute(
        """
        SELECT id, bucket FROM predictions
        WHERE match_id = ? AND innings = ? AND over = ? AND scored = 0
        """,
        (match_id, innings, over_num),
    ).fetchall()

    if not preds:
        return 0

    for p in preds:
        pts = score_prediction(p["bucket"], actual_runs)
        conn.execute(
            """
            UPDATE predictions
            SET actual_runs = ?, actual_bucket = ?, points = ?, scored = 1
            WHERE id = ?
            """,
            (actual_runs, actual_bucket, pts, int(p["id"])),
        )
    return len(preds)


def _generate_and_broadcast_commentary(match_id: str, ball_dict: Dict[str, Any]) -> None:
    """Background worker: generate 1-line commentary from ball data only, update DB, broadcast."""
    seq = ball_dict["seq"]
    try:
        commentary = generate_ball_commentary(ball_dict)
        conn = get_conn()
        try:
            conn.execute(
                """
                UPDATE balls
                SET commentary = ?, commentary_pending = 0
                WHERE match_id = ? AND seq = ?
                """,
                (commentary, match_id, seq),
            )
            conn.commit()
        finally:
            conn.close()

        hub.broadcast(
            match_id,
            {
                "type": "commentary_update",
                "match_id": match_id,
                "seq": seq,
                "commentary": commentary,
            },
        )
    except Exception as exc:
        logger.warning("Async commentary update failed for seq=%s: %s", seq, exc)


def simulate_next_ball(match_id: str = DEMO_MATCH_ID) -> Optional[Dict[str, Any]]:
    """
    Atomically generate, persist, and broadcast the next ball for match_id.
    AI commentary is generated asynchronously in a background thread so ball
    save + broadcast completes immediately (<100ms).
    """
    lock = _get_match_lock(match_id)
    with lock:
        conn = get_conn()
        leaderboard_changed = False
        try:
            match_row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
            if not match_row:
                return None

            cycle = int(match_row["cycle"])
            innings = int(match_row["innings"])
            max_overs = int(match_row["max_overs"])

            # If previous cycle just completed, roll cleanly to a new match cycle while keeping seq rising
            if match_row["status"] == "completed":
                _bank_predictions_for_new_cycle(conn, match_id)
                cycle += 1
                innings = 1
                conn.execute(
                    """
                    UPDATE matches
                    SET cycle = ?, innings = 1, status = 'live', status_text = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (cycle, f"{match_row['team_a_name']} batting first", utc_now_iso(), match_id),
                )
                conn.commit()
                match_row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()

            # Compute current innings state from DB
            agg = conn.execute(
                """
                SELECT
                    COALESCE(SUM(total_runs), 0) AS runs,
                    COALESCE(SUM(is_wicket), 0) AS wickets,
                    COALESCE(SUM(is_legal), 0) AS legal_balls
                FROM balls
                WHERE match_id = ? AND cycle = ? AND innings = ?
                """,
                (match_id, cycle, innings),
            ).fetchone()
            curr_runs = int(agg["runs"])
            curr_wickets = int(agg["wickets"])
            curr_legal = int(agg["legal_balls"])

            completed_overs = curr_legal // 6
            balls_in_over = curr_legal % 6
            over_num = completed_overs + 1
            ball_in_over = balls_in_over + 1
            display_ball = f"{completed_overs}.{ball_in_over}"

            batter, bowler = _pick_players(innings, over_num, curr_wickets)
            outcome = _generate_delivery_outcome()

            # Strictly increasing seq across all cycles for this match
            seq_row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM balls WHERE match_id = ?",
                (match_id,),
            ).fetchone()
            next_seq = int(seq_row["max_seq"]) + 1
            now_iso = utc_now_iso()

            conn.execute(
                """
                INSERT INTO balls (
                    match_id, seq, cycle, innings, over_num, ball_in_over, display_ball,
                    batter, bowler, runs_off_bat, extra_runs, total_runs, extra_type,
                    is_legal, is_wicket, wicket_type, commentary, commentary_pending, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', 1, ?)
                """,
                (
                    match_id,
                    next_seq,
                    cycle,
                    innings,
                    over_num,
                    ball_in_over,
                    display_ball,
                    batter,
                    bowler,
                    outcome["runs_off_bat"],
                    outcome["extra_runs"],
                    outcome["total_runs"],
                    outcome["extra_type"],
                    outcome["is_legal"],
                    outcome["is_wicket"],
                    outcome["wicket_type"],
                    now_iso,
                ),
            )

            new_runs = curr_runs + outcome["total_runs"]
            new_wickets = curr_wickets + outcome["is_wicket"]
            new_legal = curr_legal + outcome["is_legal"]

            # Score predictions if this legal ball completed the over
            if outcome["is_legal"] == 1 and new_legal % 6 == 0:
                scored_count = _score_completed_over(conn, match_id, cycle, innings, over_num)
                if scored_count > 0:
                    leaderboard_changed = True

            # Determine innings/match transitions
            status = "live"
            status_text = (
                f"{match_row['team_a_name']} batting"
                if innings == 1
                else f"{match_row['team_b_name']} chasing"
            )
            new_innings = innings

            if innings == 1:
                if new_legal >= max_overs * 6 or new_wickets >= 10:
                    target = new_runs + 1
                    new_innings = 2
                    status_text = f"Innings break — {match_row['team_b_name']} need {target} runs to win"
                else:
                    status_text = f"{match_row['team_a_name']} batting first"
            else:
                inn1_row = conn.execute(
                    """
                    SELECT COALESCE(SUM(total_runs), 0) AS runs
                    FROM balls
                    WHERE match_id = ? AND cycle = ? AND innings = 1
                    """,
                    (match_id, cycle),
                ).fetchone()
                inn1_runs = int(inn1_row["runs"])
                target = inn1_runs + 1
                if new_runs >= target:
                    status = "completed"
                    wkts_left = max(0, 10 - new_wickets)
                    status_text = f"{match_row['team_b_name']} won by {wkts_left} wickets! New match starting..."
                elif new_legal >= max_overs * 6 or new_wickets >= 10:
                    status = "completed"
                    if new_runs == inn1_runs:
                        status_text = "Match tied! New match starting..."
                    else:
                        margin = inn1_runs - new_runs
                        status_text = f"{match_row['team_a_name']} won by {margin} runs! New match starting..."
                else:
                    need = target - new_runs
                    rem = max_overs * 6 - new_legal
                    status_text = f"{match_row['team_b_name']} need {need} runs in {rem} balls"

            conn.execute(
                """
                UPDATE matches
                SET innings = ?, status = ?, status_text = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_innings, status, status_text, now_iso, match_id),
            )
            conn.commit()

            ball_row = conn.execute(
                "SELECT * FROM balls WHERE match_id = ? AND seq = ?",
                (match_id, next_seq),
            ).fetchone()
            ball_dict = serialize_ball_row(ball_row)
            snapshot = compute_match_snapshot(conn, match_id)
            leaderboard = get_leaderboard(conn, match_id) if leaderboard_changed else None
        finally:
            conn.close()

        # Broadcast ball IMMEDIATELY (non-blocking)
        hub.broadcast(match_id, {"type": "ball", **ball_dict})
        if snapshot is not None:
            hub.broadcast(match_id, {"type": "match_update", "match": snapshot})
        if leaderboard is not None:
            hub.broadcast(match_id, {"type": "leaderboard_update", "leaderboard": leaderboard})

        # Kick off async AI commentary generation (updates DB + broadcasts commentary_update)
        _commentary_executor.submit(_generate_and_broadcast_commentary, match_id, ball_dict)

        return {"ball": ball_dict, "match": snapshot}


def _simulator_loop() -> None:
    logger.info(
        "Simulator daemon started for match '%s' (interval %.2fs)",
        DEMO_MATCH_ID,
        SIMULATOR_INTERVAL_SECONDS,
    )
    while not _stop_event.is_set():
        try:
            simulate_next_ball(DEMO_MATCH_ID)
        except Exception as exc:
            logger.exception("Error in simulator loop: %s", exc)
        _stop_event.wait(SIMULATOR_INTERVAL_SECONDS)


def start_simulator_once() -> None:
    """Start the background demo match simulator daemon thread exactly once."""
    global _simulator_started
    if not AUTO_SIMULATE:
        logger.info("AUTO_SIMULATE disabled; background simulator not started.")
        return
    with _simulator_start_lock:
        if _simulator_started:
            return
        _simulator_started = True
        thread = threading.Thread(
            target=_simulator_loop,
            name="krikbuzz-demo-simulator",
            daemon=True,
        )
        thread.start()
