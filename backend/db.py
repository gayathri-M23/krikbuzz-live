"""SQLite database initialization, schema, and thread-safe connection helpers."""

import sqlite3
from datetime import datetime, timezone
from werkzeug.security import generate_password_hash

from config import (
    DB_PATH,
    DEFAULT_ADMIN_EMAIL,
    DEFAULT_ADMIN_NAME,
    DEFAULT_ADMIN_PASSWORD,
    DEMO_MATCH_ID,
    DEMO_MAX_OVERS,
    TEAM_A,
    TEAM_B,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=15000;")
    return conn


def init_db(db_path: str = DB_PATH) -> None:
    conn = get_conn(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('fan', 'admin')) DEFAULT 'fan',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS matches (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                venue TEXT NOT NULL,
                team_a_code TEXT NOT NULL,
                team_a_name TEXT NOT NULL,
                team_b_code TEXT NOT NULL,
                team_b_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'live',
                status_text TEXT NOT NULL DEFAULT 'Live',
                cycle INTEGER NOT NULL DEFAULT 1,
                innings INTEGER NOT NULL DEFAULT 1,
                max_overs INTEGER NOT NULL DEFAULT 20,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS balls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                cycle INTEGER NOT NULL DEFAULT 1,
                innings INTEGER NOT NULL,
                over_num INTEGER NOT NULL,
                ball_in_over INTEGER NOT NULL,
                display_ball TEXT NOT NULL,
                batter TEXT NOT NULL,
                bowler TEXT NOT NULL,
                runs_off_bat INTEGER NOT NULL DEFAULT 0,
                extra_runs INTEGER NOT NULL DEFAULT 0,
                total_runs INTEGER NOT NULL DEFAULT 0,
                extra_type TEXT,
                is_legal INTEGER NOT NULL DEFAULT 1,
                is_wicket INTEGER NOT NULL DEFAULT 0,
                wicket_type TEXT,
                commentary TEXT NOT NULL DEFAULT '',
                commentary_pending INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                UNIQUE(match_id, seq),
                FOREIGN KEY(match_id) REFERENCES matches(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_balls_match_seq
                ON balls(match_id, seq ASC);

            CREATE INDEX IF NOT EXISTS idx_balls_match_cycle_innings_over
                ON balls(match_id, cycle, innings, over_num);

            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                innings INTEGER NOT NULL,
                over INTEGER NOT NULL,
                bucket TEXT NOT NULL CHECK(bucket IN ('0-5', '6-10', '11+')),
                actual_runs INTEGER,
                actual_bucket TEXT,
                points INTEGER NOT NULL DEFAULT 0,
                scored INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                UNIQUE(match_id, user_id, innings, over),
                FOREIGN KEY(match_id) REFERENCES matches(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS leaderboard_banked (
                match_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                points INTEGER NOT NULL DEFAULT 0,
                exact_hits INTEGER NOT NULL DEFAULT 0,
                adjacent_hits INTEGER NOT NULL DEFAULT 0,
                predictions_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(match_id, user_id),
                FOREIGN KEY(match_id) REFERENCES matches(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                match_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                user_name TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(match_id) REFERENCES matches(id) ON DELETE CASCADE,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_chat_match_id
                ON chat_messages(match_id, id DESC);
            """
        )

        # Seed default admin user if not present
        existing_admin = conn.execute(
            "SELECT id FROM users WHERE email = ?", (DEFAULT_ADMIN_EMAIL,)
        ).fetchone()
        if not existing_admin:
            conn.execute(
                """
                INSERT INTO users (email, password_hash, name, role, created_at)
                VALUES (?, ?, ?, 'admin', ?)
                """,
                (
                    DEFAULT_ADMIN_EMAIL,
                    generate_password_hash(DEFAULT_ADMIN_PASSWORD),
                    DEFAULT_ADMIN_NAME,
                    utc_now_iso(),
                ),
            )

        # Seed always-live demo match if not present
        existing_demo = conn.execute(
            "SELECT id FROM matches WHERE id = ?", (DEMO_MATCH_ID,)
        ).fetchone()
        if not existing_demo:
            conn.execute(
                """
                INSERT INTO matches (
                    id, title, venue,
                    team_a_code, team_a_name, team_b_code, team_b_name,
                    status, status_text, cycle, innings, max_overs, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?)
                """,
                (
                    DEMO_MATCH_ID,
                    f"{TEAM_A['name']} vs {TEAM_B['name']}",
                    "Wankhede Stadium, Mumbai",
                    TEAM_A["code"],
                    TEAM_A["name"],
                    TEAM_B["code"],
                    TEAM_B["name"],
                    "live",
                    f"{TEAM_A['name']} batting first",
                    DEMO_MAX_OVERS,
                    utc_now_iso(),
                ),
            )

        conn.commit()
    finally:
        conn.close()


def get_leaderboard(conn: sqlite3.Connection, match_id: str):
    """Return live sorted leaderboard combining banked cycle scores + active predictions."""
    rows = conn.execute(
        """
        WITH combined AS (
            SELECT
                user_id,
                SUM(points) AS points,
                SUM(exact_hits) AS exact_hits,
                SUM(adjacent_hits) AS adjacent_hits,
                SUM(predictions_count) AS predictions_count
            FROM (
                SELECT
                    user_id,
                    points,
                    CASE WHEN scored = 1 AND points = 10 THEN 1 ELSE 0 END AS exact_hits,
                    CASE WHEN scored = 1 AND points = 3 THEN 1 ELSE 0 END AS adjacent_hits,
                    1 AS predictions_count
                FROM predictions
                WHERE match_id = ?
                UNION ALL
                SELECT
                    user_id,
                    points,
                    exact_hits,
                    adjacent_hits,
                    predictions_count
                FROM leaderboard_banked
                WHERE match_id = ?
            )
            GROUP BY user_id
        )
        SELECT
            u.id AS user_id,
            u.name,
            u.email,
            c.points,
            c.exact_hits,
            c.adjacent_hits,
            c.predictions_count
        FROM combined c
        JOIN users u ON u.id = c.user_id
        ORDER BY c.points DESC, c.exact_hits DESC, c.predictions_count ASC, u.name ASC
        """,
        (match_id, match_id),
    ).fetchall()

    result = []
    for idx, r in enumerate(rows, start=1):
        result.append(
            {
                "rank": idx,
                "user_id": int(r["user_id"]),
                "name": r["name"],
                "points": int(r["points"]),
                "exact_hits": int(r["exact_hits"]),
                "adjacent_hits": int(r["adjacent_hits"]),
                "predictions_count": int(r["predictions_count"]),
            }
        )
    return result
