"""Pure cricket scoring rules, prediction scoring, and grounded stats computation."""

from typing import Any, Dict, List, Optional

VALID_BUCKETS = ("0-5", "6-10", "11+")
BUCKET_ORDER = {"0-5": 0, "6-10": 1, "11+": 2}


def format_overs(legal_balls: int) -> str:
    """Format legal ball count as completedOvers.ballsInOver (e.g. 14 -> '2.2')."""
    if legal_balls < 0:
        legal_balls = 0
    completed = legal_balls // 6
    remainder = legal_balls % 6
    return f"{completed}.{remainder}"


def compute_run_rate(total_runs: int, legal_balls: int) -> float:
    """Compute run rate = totalRuns / (legalBalls / 6), safely handling 0 legal balls."""
    if legal_balls <= 0:
        return 0.0
    overs = legal_balls / 6.0
    return round(total_runs / overs, 2)


def bucket_for_runs(runs: int) -> str:
    """Map an over's total runs to a prediction bucket."""
    if runs <= 5:
        return "0-5"
    if runs <= 10:
        return "6-10"
    return "11+"


def score_prediction(predicted_bucket: str, actual_runs: int) -> int:
    """Score a prediction: exact=10, adjacent=3, otherwise=0."""
    actual_bucket = bucket_for_runs(actual_runs)
    if predicted_bucket == actual_bucket:
        return 10
    p_idx = BUCKET_ORDER.get(predicted_bucket)
    a_idx = BUCKET_ORDER.get(actual_bucket)
    if p_idx is not None and a_idx is not None and abs(p_idx - a_idx) == 1:
        return 3
    return 0


def _compute_innings_stats(balls: List[Dict[str, Any]]) -> Dict[str, Any]:
    total_runs = 0
    wickets = 0
    legal_balls = 0
    extras_total = 0
    fours = 0
    sixes = 0
    batters: Dict[str, Dict[str, Any]] = {}
    bowlers: Dict[str, Dict[str, Any]] = {}

    for b in balls:
        runs_off_bat = int(b.get("runs_off_bat", 0))
        extra_runs = int(b.get("extra_runs", 0))
        total_ball_runs = int(b.get("total_runs", runs_off_bat + extra_runs))
        is_legal = bool(b.get("is_legal", True))
        is_wicket = bool(b.get("is_wicket", False))
        extra_type = b.get("extra_type") or ""
        batter = b.get("batter") or "Unknown"
        bowler = b.get("bowler") or "Unknown"

        total_runs += total_ball_runs
        extras_total += extra_runs
        if is_legal:
            legal_balls += 1
        if is_wicket:
            wickets += 1

        # Batter stats (wides don't count as ball faced)
        bat_stat = batters.setdefault(
            batter, {"name": batter, "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": False}
        )
        bat_stat["runs"] += runs_off_bat
        if extra_type != "wide":
            bat_stat["balls"] += 1
        if runs_off_bat == 4:
            bat_stat["fours"] += 1
            fours += 1
        elif runs_off_bat == 6:
            bat_stat["sixes"] += 1
            sixes += 1
        if is_wicket:
            bat_stat["out"] = True

        # Bowler stats (byes/leg-byes don't count against bowler runs)
        bowl_stat = bowlers.setdefault(
            bowler, {"name": bowler, "runs": 0, "legal_balls": 0, "wickets": 0}
        )
        if extra_type in ("bye", "leg-bye"):
            bowler_charged = runs_off_bat
        else:
            bowler_charged = total_ball_runs
        bowl_stat["runs"] += bowler_charged
        if is_legal:
            bowl_stat["legal_balls"] += 1
        if is_wicket and (b.get("wicket_type") or "").lower() != "run out":
            bowl_stat["wickets"] += 1

    batter_list = []
    for stat in batters.values():
        sr = round((stat["runs"] / stat["balls"]) * 100, 1) if stat["balls"] > 0 else 0.0
        batter_list.append({**stat, "strike_rate": sr})
    batter_list.sort(key=lambda x: (-x["runs"], x["balls"], x["name"]))

    bowler_list = []
    for stat in bowlers.values():
        econ = compute_run_rate(stat["runs"], stat["legal_balls"])
        bowler_list.append(
            {
                **stat,
                "overs": format_overs(stat["legal_balls"]),
                "economy": econ,
            }
        )
    bowler_list.sort(key=lambda x: (-x["wickets"], x["runs"], x["name"]))

    return {
        "total_runs": total_runs,
        "wickets": wickets,
        "legal_balls": legal_balls,
        "overs": format_overs(legal_balls),
        "run_rate": compute_run_rate(total_runs, legal_balls),
        "extras": extras_total,
        "fours": fours,
        "sixes": sixes,
        "batters": batter_list,
        "bowlers": bowler_list,
    }


def serialize_ball_row(row) -> Dict[str, Any]:
    """Convert a SQLite ball row into the canonical API/WebSocket JSON shape."""
    return {
        "seq": int(row["seq"]),
        "match_id": row["match_id"],
        "cycle": int(row["cycle"]),
        "innings": int(row["innings"]),
        "over": int(row["over_num"]),
        "ball_in_over": int(row["ball_in_over"]),
        "display_ball": row["display_ball"],
        "batter": row["batter"],
        "bowler": row["bowler"],
        "runs_off_bat": int(row["runs_off_bat"]),
        "extra_runs": int(row["extra_runs"]),
        "total_runs": int(row["total_runs"]),
        "extra_type": row["extra_type"],
        "is_legal": bool(row["is_legal"]),
        "is_wicket": bool(row["is_wicket"]),
        "wicket_type": row["wicket_type"],
        "commentary": row["commentary"] or "",
        "commentary_pending": bool(row["commentary_pending"]),
        "created_at": row["created_at"],
    }


def compute_match_snapshot(conn, match_id: str) -> Optional[Dict[str, Any]]:
    """Compute exact scoreboard + match stats for the current cycle directly from SQLite."""
    match_row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    if not match_row:
        return None

    cycle = int(match_row["cycle"])
    current_innings = int(match_row["innings"])
    max_overs = int(match_row["max_overs"])

    ball_rows = conn.execute(
        """
        SELECT * FROM balls
        WHERE match_id = ? AND cycle = ?
        ORDER BY seq ASC
        """,
        (match_id, cycle),
    ).fetchall()

    balls = [serialize_ball_row(r) for r in ball_rows]
    inn1_balls = [b for b in balls if b["innings"] == 1]
    inn2_balls = [b for b in balls if b["innings"] == 2]

    inn1_stats = _compute_innings_stats(inn1_balls)
    inn2_stats = _compute_innings_stats(inn2_balls)

    active_stats = inn1_stats if current_innings == 1 else inn2_stats
    active_balls = inn1_balls if current_innings == 1 else inn2_balls

    target = inn1_stats["total_runs"] + 1 if current_innings == 2 else None
    runs_needed = None
    balls_remaining = None
    required_run_rate = None
    if current_innings == 2 and target is not None:
        runs_needed = max(0, target - inn2_stats["total_runs"])
        balls_remaining = max(0, max_overs * 6 - inn2_stats["legal_balls"])
        required_run_rate = compute_run_rate(runs_needed, balls_remaining)

    # Determine next open over (has not started yet)
    completed_overs = active_stats["legal_balls"] // 6
    started_overs = {b["over"] for b in active_balls}
    current_over = completed_overs + 1
    if current_over in started_overs or current_over <= completed_overs:
        next_open_over = current_over + 1
    else:
        next_open_over = current_over
    if next_open_over > max_overs:
        next_open_over = None

    # Last seq across ALL cycles for this match (for WS reconnect cursor)
    last_seq_row = conn.execute(
        "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM balls WHERE match_id = ?",
        (match_id,),
    ).fetchone()
    last_seq = int(last_seq_row["max_seq"])

    # Current over pills (balls in the active or most recently completed over)
    if active_balls:
        latest_over = active_balls[-1]["over"]
        current_over_balls = [
            {
                "seq": b["seq"],
                "label": _ball_chip_label(b),
                "is_wicket": b["is_wicket"],
                "runs": b["total_runs"],
                "extra_type": b["extra_type"],
            }
            for b in active_balls
            if b["over"] == latest_over
        ]
    else:
        current_over_balls = []

    batting_team = match_row["team_a_name"] if current_innings == 1 else match_row["team_b_name"]
    bowling_team = match_row["team_b_name"] if current_innings == 1 else match_row["team_a_name"]

    top_scorer = active_stats["batters"][0] if active_stats["batters"] else None
    top_wicket_taker = (
        active_stats["bowlers"][0]
        if active_stats["bowlers"] and active_stats["bowlers"][0]["wickets"] > 0
        else (active_stats["bowlers"][0] if active_stats["bowlers"] else None)
    )

    last_ball = balls[-1] if balls else None

    return {
        "id": match_row["id"],
        "title": match_row["title"],
        "venue": match_row["venue"],
        "status": match_row["status"],
        "status_text": match_row["status_text"],
        "cycle": cycle,
        "innings": current_innings,
        "max_overs": max_overs,
        "team_a": {"code": match_row["team_a_code"], "name": match_row["team_a_name"]},
        "team_b": {"code": match_row["team_b_code"], "name": match_row["team_b_name"]},
        "batting_team": batting_team,
        "bowling_team": bowling_team,
        "total_runs": active_stats["total_runs"],
        "wickets": active_stats["wickets"],
        "legal_balls": active_stats["legal_balls"],
        "overs": active_stats["overs"],
        "run_rate": active_stats["run_rate"],
        "extras": active_stats["extras"],
        "fours": active_stats["fours"],
        "sixes": active_stats["sixes"],
        "target": target,
        "runs_needed": runs_needed,
        "balls_remaining": balls_remaining,
        "required_run_rate": required_run_rate,
        "completed_overs": completed_overs,
        "current_over": current_over if current_over <= max_overs else max_overs,
        "next_open_over": next_open_over,
        "started_overs": sorted(started_overs),
        "last_seq": last_seq,
        "top_scorer": top_scorer,
        "top_wicket_taker": top_wicket_taker,
        "batters": active_stats["batters"],
        "bowlers": active_stats["bowlers"],
        "current_over_balls": current_over_balls,
        "last_ball": last_ball,
        "innings_summary": {
            "1": {
                "team": match_row["team_a_name"],
                "total_runs": inn1_stats["total_runs"],
                "wickets": inn1_stats["wickets"],
                "overs": inn1_stats["overs"],
                "run_rate": inn1_stats["run_rate"],
            },
            "2": {
                "team": match_row["team_b_name"],
                "total_runs": inn2_stats["total_runs"],
                "wickets": inn2_stats["wickets"],
                "overs": inn2_stats["overs"],
                "run_rate": inn2_stats["run_rate"],
            },
        },
        "updated_at": match_row["updated_at"],
    }


def compute_grounded_stats_for_ai(conn, match_id: str) -> Optional[Dict[str, Any]]:
    """Build a strictly grounded JSON dictionary of exact match facts from SQLite."""
    snapshot = compute_match_snapshot(conn, match_id)
    if not snapshot:
        return None

    ball_rows = conn.execute(
        """
        SELECT * FROM balls
        WHERE match_id = ? AND cycle = ?
        ORDER BY seq DESC
        LIMIT 8
        """,
        (match_id, snapshot["cycle"]),
    ).fetchall()
    recent_balls = [
        {
            "seq": int(r["seq"]),
            "innings": int(r["innings"]),
            "over_ball": r["display_ball"],
            "batter": r["batter"],
            "bowler": r["bowler"],
            "runs_off_bat": int(r["runs_off_bat"]),
            "extra_runs": int(r["extra_runs"]),
            "total_runs": int(r["total_runs"]),
            "extra_type": r["extra_type"],
            "is_legal": bool(r["is_legal"]),
            "is_wicket": bool(r["is_wicket"]),
            "wicket_type": r["wicket_type"],
            "commentary": r["commentary"] or "",
        }
        for r in reversed(ball_rows)
    ]

    return {
        "match_title": snapshot["title"],
        "venue": snapshot["venue"],
        "status": snapshot["status"],
        "status_text": snapshot["status_text"],
        "innings": snapshot["innings"],
        "max_overs": snapshot["max_overs"],
        "batting_team": snapshot["batting_team"],
        "bowling_team": snapshot["bowling_team"],
        "total_runs": snapshot["total_runs"],
        "wickets": snapshot["wickets"],
        "legal_balls": snapshot["legal_balls"],
        "overs": snapshot["overs"],
        "run_rate": snapshot["run_rate"],
        "extras": snapshot["extras"],
        "fours": snapshot["fours"],
        "sixes": snapshot["sixes"],
        "target": snapshot["target"],
        "runs_needed": snapshot["runs_needed"],
        "balls_remaining": snapshot["balls_remaining"],
        "required_run_rate": snapshot["required_run_rate"],
        "top_scorer": snapshot["top_scorer"],
        "top_wicket_taker": snapshot["top_wicket_taker"],
        "batters": snapshot["batters"],
        "bowlers": snapshot["bowlers"],
        "innings_summary": snapshot["innings_summary"],
        "recent_balls": recent_balls,
    }


def _ball_chip_label(ball: Dict[str, Any]) -> str:
    if ball.get("is_wicket"):
        return "W"
    et = ball.get("extra_type")
    if et == "wide":
        return f"{ball['total_runs']}WD" if ball["total_runs"] > 1 else "WD"
    if et == "no-ball":
        return f"{ball['total_runs']}NB" if ball["total_runs"] > 1 else "NB"
    if et == "bye":
        return f"{ball['total_runs']}B"
    if et == "leg-bye":
        return f"{ball['total_runs']}LB"
    return str(ball["total_runs"])
