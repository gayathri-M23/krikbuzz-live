"""Configuration and constants for Krikbuzz Live backend."""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.getenv("DB_PATH", os.path.join(BASE_DIR, "krikbuzz.db"))

JWT_SECRET = os.getenv("JWT_SECRET", "krikbuzz-live-dev-secret-change-in-production")
JWT_ALGORITHM = "HS256"
JWT_EXP_HOURS = int(os.getenv("JWT_EXP_HOURS", "24"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()

# Default seeded admin account (documented in README.md)
DEFAULT_ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@krikbuzz.live").strip().lower()
DEFAULT_ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@12345")
DEFAULT_ADMIN_NAME = os.getenv("ADMIN_NAME", "Match Admin").strip()

# Simulator settings
DEMO_MATCH_ID = "demo"
SIMULATOR_INTERVAL_SECONDS = float(os.getenv("SIMULATOR_INTERVAL_SECONDS", "2.8"))
DEMO_MAX_OVERS = int(os.getenv("DEMO_MAX_OVERS", "20"))
AUTO_SIMULATE = os.getenv("AUTO_SIMULATE", "true").strip().lower() in ("1", "true", "yes")

# Chat rate limiting
CHAT_RATE_LIMIT_MAX = int(os.getenv("CHAT_RATE_LIMIT_MAX", "5"))
CHAT_RATE_LIMIT_WINDOW_SECONDS = float(os.getenv("CHAT_RATE_LIMIT_WINDOW_SECONDS", "10"))

# CORS origins
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
]

# Demo match teams and rosters
TEAM_A = {
    "code": "IND",
    "name": "Mumbai Mavericks",
    "players": [
        "R. Sharma",
        "V. Kohli",
        "S. Yadav",
        "R. Pant",
        "H. Pandya",
        "R. Jadeja",
        "A. Patel",
        "J. Bumrah",
        "M. Shami",
        "K. Yadav",
        "A. Singh",
    ],
    "bowlers": [
        "J. Bumrah",
        "M. Shami",
        "K. Yadav",
        "H. Pandya",
        "R. Jadeja",
        "A. Singh",
    ],
}

TEAM_B = {
    "code": "AUS",
    "name": "Sydney Strikers",
    "players": [
        "T. Head",
        "D. Warner",
        "M. Marsh",
        "G. Maxwell",
        "S. Smith",
        "M. Stoinis",
        "J. Inglis",
        "P. Cummins",
        "M. Starc",
        "J. Hazlewood",
        "A. Zampa",
    ],
    "bowlers": [
        "P. Cummins",
        "M. Starc",
        "J. Hazlewood",
        "A. Zampa",
        "M. Stoinis",
        "G. Maxwell",
    ],
}
