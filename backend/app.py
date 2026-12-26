"""Krikbuzz Live — Flask REST + WebSocket backend server."""

import functools
import logging
import os
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Deque, Dict, Optional

import jwt
from flask import Flask, g, jsonify, request
from flask_cors import CORS
from flask_sock import Sock
from werkzeug.security import check_password_hash, generate_password_hash

from ai_service import answer_match_question, moderate_chat_message
from config import (
    CHAT_RATE_LIMIT_MAX,
    CHAT_RATE_LIMIT_WINDOW_SECONDS,
    CORS_ORIGINS,
    JWT_ALGORITHM,
    JWT_EXP_HOURS,
    JWT_SECRET,
)
from cricket import (
    VALID_BUCKETS,
    compute_grounded_stats_for_ai,
    compute_match_snapshot,
    serialize_ball_row,
)
from db import get_conn, get_leaderboard, init_db, utc_now_iso
from simulator import simulate_next_ball, start_simulator_once
from ws_hub import hub, stream_match_events

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Initialize DB on module load (works for both `python app.py` and `gunicorn app:app`)
init_db()

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": CORS_ORIGINS}})
sock = Sock(app)

# Per-user sliding window chat rate limiter: user_id -> deque of timestamps
_chat_rate_lock = threading.Lock()
_chat_timestamps: Dict[int, Deque[float]] = defaultdict(deque)


def _create_token(user_row) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_row["id"]),
        "email": user_row["email"],
        "name": user_row["name"],
        "role": user_row["role"],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXP_HOURS)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _serialize_user(user_row) -> Dict[str, Any]:
    return {
        "id": int(user_row["id"]),
        "email": user_row["email"],
        "name": user_row["name"],
        "role": user_row["role"],
    }


def _extract_bearer_user():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None, "Missing or invalid Authorization header."
    token = auth_header[7:].strip()
    if not token:
        return None, "Empty bearer token."
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None, "Token has expired."
    except jwt.InvalidTokenError:
        return None, "Invalid authentication token."

    conn = get_conn()
    try:
        user = conn.execute(
            "SELECT id, email, name, role FROM users WHERE id = ?",
            (int(payload["sub"]),),
        ).fetchone()
    finally:
        conn.close()

    if not user:
        return None, "User no longer exists."
    return user, None


def require_auth(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        user, err = _extract_bearer_user()
        if user is None:
            return jsonify({"error": err}), 401
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def require_admin(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        user, err = _extract_bearer_user()
        if user is None:
            return jsonify({"error": err}), 401
        if user["role"] != "admin":
            return jsonify({"error": "Admin privileges required."}), 403
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def _check_chat_rate_limit(user_id: int) -> Optional[float]:
    """Return retry-after seconds if rate limit exceeded, else None."""
    now = time.monotonic()
    cutoff = now - CHAT_RATE_LIMIT_WINDOW_SECONDS
    with _chat_rate_lock:
        dq = _chat_timestamps[user_id]
        while dq and dq[0] <= cutoff:
            dq.popleft()
        if len(dq) >= CHAT_RATE_LIMIT_MAX:
            retry_after = max(0.1, CHAT_RATE_LIMIT_WINDOW_SECONDS - (now - dq[0]))
            return round(retry_after, 1)
        dq.append(now)
        return None


def _ensure_match_exists(conn, match_id: str) -> bool:
    row = conn.execute("SELECT id FROM matches WHERE id = ?", (match_id,)).fetchone()
    return row is not None


# ---------------------------------------------------------------------------
# 1. Health check
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health():
    return jsonify({"status": "ok"})


# ---------------------------------------------------------------------------
# 2. Auth: Signup & Login
# ---------------------------------------------------------------------------
@app.post("/api/auth/signup")
def signup():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    name = str(data.get("name") or "").strip()

    if not email or "@" not in email:
        return jsonify({"error": "A valid email address is required."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters."}), 400
    if not name or len(name) > 60:
        return jsonify({"error": "Name is required (max 60 characters)."}), 400

    conn = get_conn()
    try:
        try:
            cur = conn.execute(
                """
                INSERT INTO users (email, password_hash, name, role, created_at)
                VALUES (?, ?, ?, 'fan', ?)
                """,
                (email, generate_password_hash(password), name, utc_now_iso()),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            return jsonify({"error": "An account with that email already exists."}), 409

        user = conn.execute(
            "SELECT id, email, name, role FROM users WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    finally:
        conn.close()

    token = _create_token(user)
    return jsonify({"token": token, "user": _serialize_user(user)}), 201


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    conn = get_conn()
    try:
        user = conn.execute(
            "SELECT id, email, name, role, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    finally:
        conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password."}), 401

    token = _create_token(user)
    return jsonify({"token": token, "user": _serialize_user(user)}), 200


@app.get("/api/auth/me")
@require_auth
def auth_me():
    return jsonify({"user": _serialize_user(g.current_user)})


# ---------------------------------------------------------------------------
# 3. Matches list & match detail
# ---------------------------------------------------------------------------
@app.get("/api/matches")
def list_matches():
    conn = get_conn()
    try:
        rows = conn.execute("SELECT id FROM matches ORDER BY CASE WHEN id = 'demo' THEN 0 ELSE 1 END, id ASC").fetchall()
        matches = []
        for r in rows:
            snap = compute_match_snapshot(conn, r["id"])
            if snap:
                matches.append(snap)
    finally:
        conn.close()
    return jsonify(matches)


@app.get("/api/matches/<match_id>")
def get_match(match_id: str):
    conn = get_conn()
    try:
        snap = compute_match_snapshot(conn, match_id)
    finally:
        conn.close()
    if not snap:
        return jsonify({"error": "Match not found."}), 404
    return jsonify(snap)


# ---------------------------------------------------------------------------
# 4. Balls catch-up endpoint
# ---------------------------------------------------------------------------
@app.get("/api/matches/<match_id>/balls")
def get_balls(match_id: str):
    since_raw = request.args.get("since", "0")
    try:
        since_seq = int(since_raw)
    except ValueError:
        return jsonify({"error": "Query parameter 'since' must be an integer."}), 400
    if since_seq < 0:
        since_seq = 0

    conn = get_conn()
    try:
        if not _ensure_match_exists(conn, match_id):
            return jsonify({"error": "Match not found."}), 404
        rows = conn.execute(
            """
            SELECT * FROM balls
            WHERE match_id = ? AND seq > ?
            ORDER BY seq ASC
            """,
            (match_id, since_seq),
        ).fetchall()
    finally:
        conn.close()

    return jsonify({"balls": [serialize_ball_row(r) for r in rows]})


# ---------------------------------------------------------------------------
# 5. WebSocket endpoint: /ws?matchId=<id>&since=<seq>
# ---------------------------------------------------------------------------
@sock.route("/ws")
def ws_endpoint(ws):
    match_id = (request.args.get("matchId") or "demo").strip()
    since_raw = request.args.get("since")
    since_seq: Optional[int] = None
    if since_raw is not None and since_raw != "":
        try:
            since_seq = int(since_raw)
        except ValueError:
            since_seq = 0

    conn = get_conn()
    try:
        exists = _ensure_match_exists(conn, match_id)
    finally:
        conn.close()

    if not exists:
        ws.close(message="Match not found")
        return

    stream_match_events(ws, match_id, since_seq)


# ---------------------------------------------------------------------------
# 6. Predictions (POST create + GET list)
# ---------------------------------------------------------------------------
@app.post("/api/matches/<match_id>/predictions")
@require_auth
def create_prediction(match_id: str):
    data = request.get_json(silent=True) or {}
    bucket = str(data.get("bucket") or "").strip()
    if bucket not in VALID_BUCKETS:
        return jsonify({"error": "Bucket must be one of '0-5', '6-10', or '11+'."}), 400

    try:
        innings = int(data.get("innings"))
        over = int(data.get("over"))
    except (TypeError, ValueError):
        return jsonify({"error": "Fields 'innings' and 'over' must be integers."}), 400

    if innings not in (1, 2):
        return jsonify({"error": "Innings must be 1 or 2."}), 400

    conn = get_conn()
    try:
        match_row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
        if not match_row:
            return jsonify({"error": "Match not found."}), 404

        max_overs = int(match_row["max_overs"])
        current_innings = int(match_row["innings"])
        cycle = int(match_row["cycle"])

        if over < 1 or over > max_overs:
            return jsonify({"error": f"Over must be between 1 and {max_overs}."}), 400

        # Lock predictions if target over has already started or passed
        if innings < current_innings:
            return jsonify({"error": "Predictions for past innings are locked."}), 409

        if innings == current_innings:
            started_row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM balls
                WHERE match_id = ? AND cycle = ? AND innings = ? AND over_num = ?
                """,
                (match_id, cycle, innings, over),
            ).fetchone()
            agg_row = conn.execute(
                """
                SELECT COALESCE(SUM(is_legal), 0) AS legal_balls
                FROM balls
                WHERE match_id = ? AND cycle = ? AND innings = ?
                """,
                (match_id, cycle, innings),
            ).fetchone()
            completed_overs = int(agg_row["legal_balls"]) // 6
            if int(started_row["cnt"]) > 0 or over <= completed_overs:
                return jsonify(
                    {
                        "error": f"Predictions for innings {innings}, over {over} are locked because the over has already started."
                    }
                ), 409

        try:
            cur = conn.execute(
                """
                INSERT INTO predictions (
                    match_id, user_id, innings, over, bucket, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (match_id, int(g.current_user["id"]), innings, over, bucket, utc_now_iso()),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            return jsonify(
                {
                    "error": f"You already submitted a prediction for innings {innings}, over {over}."
                }
            ), 409

        pred = conn.execute(
            "SELECT * FROM predictions WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
        leaderboard = get_leaderboard(conn, match_id)
    finally:
        conn.close()

    hub.broadcast(match_id, {"type": "leaderboard_update", "leaderboard": leaderboard})

    return (
        jsonify(
            {
                "id": int(pred["id"]),
                "match_id": pred["match_id"],
                "user_id": int(pred["user_id"]),
                "innings": int(pred["innings"]),
                "over": int(pred["over"]),
                "bucket": pred["bucket"],
                "actual_runs": pred["actual_runs"],
                "actual_bucket": pred["actual_bucket"],
                "points": int(pred["points"]),
                "scored": bool(pred["scored"]),
                "created_at": pred["created_at"],
            }
        ),
        201,
    )


@app.get("/api/matches/<match_id>/predictions")
@require_auth
def get_my_predictions(match_id: str):
    conn = get_conn()
    try:
        if not _ensure_match_exists(conn, match_id):
            return jsonify({"error": "Match not found."}), 404
        rows = conn.execute(
            """
            SELECT * FROM predictions
            WHERE match_id = ? AND user_id = ?
            ORDER BY innings DESC, over DESC
            """,
            (match_id, int(g.current_user["id"])),
        ).fetchall()
    finally:
        conn.close()

    return jsonify(
        {
            "predictions": [
                {
                    "id": int(r["id"]),
                    "match_id": r["match_id"],
                    "user_id": int(r["user_id"]),
                    "innings": int(r["innings"]),
                    "over": int(r["over"]),
                    "bucket": r["bucket"],
                    "actual_runs": r["actual_runs"],
                    "actual_bucket": r["actual_bucket"],
                    "points": int(r["points"]),
                    "scored": bool(r["scored"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
        }
    )


# ---------------------------------------------------------------------------
# 7. Leaderboard
# ---------------------------------------------------------------------------
@app.get("/api/matches/<match_id>/leaderboard")
def leaderboard(match_id: str):
    conn = get_conn()
    try:
        if not _ensure_match_exists(conn, match_id):
            return jsonify({"error": "Match not found."}), 404
        board = get_leaderboard(conn, match_id)
    finally:
        conn.close()
    return jsonify(board)


# ---------------------------------------------------------------------------
# 8. Live Fan Chat (rate-limited + AI-moderated + WS broadcast)
# ---------------------------------------------------------------------------
@app.get("/api/matches/<match_id>/chat")
def get_chat_history(match_id: str):
    conn = get_conn()
    try:
        if not _ensure_match_exists(conn, match_id):
            return jsonify({"error": "Match not found."}), 404
        rows = conn.execute(
            """
            SELECT id, match_id, user_id, user_name, role, text, created_at
            FROM chat_messages
            WHERE match_id = ?
            ORDER BY id DESC
            LIMIT 80
            """,
            (match_id,),
        ).fetchall()
    finally:
        conn.close()

    messages = [
        {
            "id": int(r["id"]),
            "match_id": r["match_id"],
            "user_id": int(r["user_id"]),
            "user_name": r["user_name"],
            "role": r["role"],
            "text": r["text"],
            "created_at": r["created_at"],
        }
        for r in reversed(rows)
    ]
    return jsonify({"messages": messages})


@app.post("/api/matches/<match_id>/chat")
@require_auth
def post_chat_message(match_id: str):
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").strip()

    if not text:
        return jsonify({"error": "Message text cannot be empty."}), 400
    if len(text) > 300:
        return jsonify({"error": "Message must be 300 characters or fewer."}), 400

    conn = get_conn()
    try:
        if not _ensure_match_exists(conn, match_id):
            return jsonify({"error": "Match not found."}), 404
    finally:
        conn.close()

    # Rate limit check: max 5 messages per 10s per user
    user_id = int(g.current_user["id"])
    retry_after = _check_chat_rate_limit(user_id)
    if retry_after is not None:
        resp = jsonify(
            {
                "error": f"Rate limit exceeded: max {CHAT_RATE_LIMIT_MAX} messages per {int(CHAT_RATE_LIMIT_WINDOW_SECONDS)}s. Try again in {retry_after}s."
            }
        )
        resp.status_code = 429
        resp.headers["Retry-After"] = str(retry_after)
        return resp

    # AI moderation check
    allowed, reason = moderate_chat_message(text)
    if not allowed:
        return jsonify({"error": reason}), 422

    now_iso = utc_now_iso()
    conn = get_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO chat_messages (match_id, user_id, user_name, role, text, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                match_id,
                user_id,
                g.current_user["name"],
                g.current_user["role"],
                text,
                now_iso,
            ),
        )
        conn.commit()
        msg_id = cur.lastrowid
    finally:
        conn.close()

    msg = {
        "id": int(msg_id),
        "match_id": match_id,
        "user_id": user_id,
        "user_name": g.current_user["name"],
        "role": g.current_user["role"],
        "text": text,
        "created_at": now_iso,
    }
    hub.broadcast(match_id, {"type": "chat", **msg})
    return jsonify(msg), 201


# ---------------------------------------------------------------------------
# 9. Ask the Match (strictly grounded AI Q&A)
# ---------------------------------------------------------------------------
@app.post("/api/matches/<match_id>/ask")
def ask_the_match(match_id: str):
    data = request.get_json(silent=True) or {}
    question = str(data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Please provide a question."}), 400
    if len(question) > 400:
        return jsonify({"error": "Question must be 400 characters or fewer."}), 400

    conn = get_conn()
    try:
        stats = compute_grounded_stats_for_ai(conn, match_id)
    finally:
        conn.close()

    if stats is None:
        return jsonify({"error": "Match not found."}), 404

    answer = answer_match_question(question, stats)
    return jsonify(
        {
            "answer": answer,
            "stats": {
                "batting_team": stats["batting_team"],
                "bowling_team": stats["bowling_team"],
                "total_runs": stats["total_runs"],
                "wickets": stats["wickets"],
                "overs": stats["overs"],
                "run_rate": stats["run_rate"],
                "innings": stats["innings"],
                "top_scorer": stats["top_scorer"],
                "top_wicket_taker": stats["top_wicket_taker"],
            },
        }
    )


# ---------------------------------------------------------------------------
# 10. Admin-only immediate ball simulation
# ---------------------------------------------------------------------------
@app.post("/api/matches/<match_id>/simulate")
@require_admin
def simulate_now(match_id: str):
    result = simulate_next_ball(match_id)
    if result is None:
        return jsonify({"error": "Match not found."}), 404
    return jsonify(result), 201


# Start background simulator daemon on server startup
start_simulator_once()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True, use_reloader=False)
