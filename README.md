# Krikbuzz Live

A production-ready, real-time AI-powered live cricket match centre built with **Flask + WebSockets (`flask-sock`) + SQLite + Google Gemini (`google-genai`)** on the backend and **React + Vite + Tailwind CSS** on the frontend.

An always-live background simulator drives the `"demo"` match continuously (one delivery every ~2.8 seconds), looping innings and matches forever while keeping ball sequence numbers (`seq`) strictly increasing.

---

## Features

- **Live Scoreboard & Auto-Reconnecting WebSocket**: Real-time score, overs (`completedOvers.ballsInOver`, counting legal deliveries only), run rate, target/RRR, current over pills, and live WS sync status indicator with cursor-based reconnect replay (`?matchId=demo&since=<seq>`).
- **Non-Blocking AI Ball Commentary**: Every delivery is saved to SQLite and broadcast immediately (<100ms). One-line commentary is generated asynchronously in a background thread from the ball data only, persisted, and pushed as a `commentary_update` event.
- **Over Predictions & Live Leaderboard**: Predict `"0-5"`, `"6-10"`, or `"11+"` runs for the next unstarted over. DB-enforced uniqueness (`UNIQUE(match_id, user_id, innings, over)`), automatic over-start lock, and automatic scoring on over completion (`10` exact, `3` adjacent, `0` otherwise).
- **Live Fan Chat**: Real-time WebSocket fan chat with server-side sliding-window rate limiting (`5` messages / `10s` per user → HTTP `429`) and AI toxicity moderation (→ HTTP `422`).
- **Grounded "Ask the Match" AI Q&A**: Exact match stats are computed in Python from SQLite first and passed as the sole source of truth to Gemini with strict anti-hallucination instructions. Includes deterministic fallbacks when `GEMINI_API_KEY` is omitted.
- **Auth & Roles**: JWT Bearer authentication with `"fan"` (forced on signup) and seeded `"admin"` role guarding `POST /api/matches/:id/simulate`.
- **Accessible Mobile-First UI**: Sleek Cricbuzz/Hotstar-inspired dark theme, keyboard-navigable ARIA tablist (ArrowLeft/ArrowRight/Home/End), Escape-closable auth modal, and explicit loading, empty, and error states.

---

## Default Seeded Admin Credentials

| Field | Value | Env Override |
| --- | --- | --- |
| Email | `admin@krikbuzz.live` | `ADMIN_EMAIL` |
| Password | `Admin@12345` | `ADMIN_PASSWORD` |
| Role | `admin` | — |

> Change `ADMIN_PASSWORD` and `JWT_SECRET` in production.

---

## Project Structure

```text
krikbuzz-live/
├── backend/
│   ├── app.py              # Flask REST API + /ws WebSocket server
│   ├── config.py           # Environment configuration & team rosters
│   ├── db.py               # SQLite schema init, WAL mode, admin & demo seeding
│   ├── cricket.py          # Legal-ball overs, run rate, scoring & grounded stats
│   ├── ai_service.py       # Gemini commentary, moderation, grounded Q&A + fallbacks
│   ├── ws_hub.py           # Thread-safe WS hub & gap-free reconnect replay
│   ├── simulator.py        # Daemon simulator thread + async commentary executor
│   ├── test_contract.py    # Automated API & WebSocket contract tests
│   ├── requirements.txt    # Python dependencies
│   ├── Procfile            # Render start command
│   └── Dockerfile          # Containerized backend deployment
├── frontend/
│   ├── src/
│   │   ├── components/     # ScoreboardHeader, CommentaryTab, PredictionsTab, ChatTab, AskMatchTab, AuthModal
│   │   ├── hooks/          # useMatchSocket (auto-reconnect + exponential backoff + dedupe)
│   │   ├── lib/api.js      # REST client + WS URL builder
│   │   ├── App.jsx         # Main app shell & accessible tab layout
│   │   └── main.jsx
│   ├── .env.example        # Production API/WS base URLs for Vercel
│   ├── vercel.json         # SPA rewrite rules
│   ├── vite.config.js      # Local dev proxy (/api and /ws -> :5000)
│   ├── tailwind.config.js
│   └── package.json
└── README.md
```

---

## Local Development Setup

### 1. Backend (`/backend`)

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# Optional: enable Google Gemini AI (safe deterministic fallbacks work without it)
# PowerShell: $env:GEMINI_API_KEY="your-key-here"
# bash:       export GEMINI_API_KEY="your-key-here"

python app.py
```

The backend starts at `http://127.0.0.1:5000`, auto-creates `krikbuzz.db`, seeds the admin user and `"demo"` match, and immediately begins simulating live balls.

### 2. Frontend (`/frontend`)

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite automatically proxies `/api` and `/ws` requests to `http://127.0.0.1:5000`.

### 3. Run Automated Contract Tests

Self-contained (spins up an isolated temporary DB server automatically):

```bash
cd backend
python test_contract.py
```

Or run against an already running server:

```bash
BASE_URL=http://127.0.0.1:5000 python backend/test_contract.py
```

The test suite verifies:
1. `GET /api/health`
2. `POST /api/auth/signup` (enforces `role: "fan"`) & `POST /api/auth/login` (fan & admin)
3. `GET /api/matches` includes `"demo"`
4. Admin-only `POST /api/matches/demo/simulate` (`401` unauth, `403` fan, `201` admin) + strictly increasing `seq`
5. `GET /api/matches/demo/balls?since=<seq>` ascending replay
6. WebSocket `/ws?matchId=demo&since=<seq>` reconnect replay, deduplication, live ball delivery, and async `commentary_update`
7. Prediction locking (`409`), bucket validation (`400`), duplicate prevention (`409`), auto-scoring when over completes, and leaderboard update
8. Live chat AI moderation (`422`) and rate limiting (`5` allowed, `6th` → `429`)
9. Strictly grounded `POST /api/matches/demo/ask` (exact numbers + refusal for out-of-scope queries)

---

## Deployment

### Backend → Render

1. Create a new **Web Service** on Render pointing to this repository with **Root Directory** set to `backend`.
2. Choose **Python 3** (or **Docker** using `backend/Dockerfile`).
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command** (matches `Procfile`):
     ```bash
     gunicorn --worker-class gthread --workers 1 --threads 50 --timeout 0 --bind 0.0.0.0:$PORT app:app
     ```
     *(Keeping `--workers 1` with `--threads 50` keeps the in-process simulator daemon and WebSocket hub unified.)*
3. Configure Environment Variables:
   - `JWT_SECRET` — strong random string
   - `ADMIN_EMAIL` — your admin email
   - `ADMIN_PASSWORD` — strong admin password
   - `GEMINI_API_KEY` — optional Google Gemini API key
   - `CORS_ORIGINS` — your Vercel frontend URL (e.g. `https://krikbuzz-live.vercel.app`)

### Frontend → Vercel

1. Import this repository into Vercel with **Root Directory** set to `frontend`.
2. Framework Preset: **Vite** (Build: `npm run build`, Output: `dist`).
3. Set Environment Variables (from `frontend/.env.example`):
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`
   - `VITE_WS_BASE_URL=wss://<your-render-service>.onrender.com`
4. Deploy! `frontend/vercel.json` handles client-side route rewrites automatically.

---

## API Contract Summary

| Method & Path | Auth | Purpose |
| --- | --- | --- |
| `GET /api/health` | Public | Returns `{ "status": "ok" }` |
| `POST /api/auth/signup` | Public | `{ email, password, name }` → `{ token, user }` (role always `"fan"`) |
| `POST /api/auth/login` | Public | `{ email, password }` → `{ token, user }` |
| `GET /api/matches` | Public | List of matches (includes `id: "demo"`) |
| `GET /api/matches/:id/balls?since=<seq>` | Public | `{ balls: [...] }` with `seq > since`, ascending |
| `WS /ws?matchId=<id>&since=<seq>` | Public | Reconnect replay + live stream (`ball`, `commentary_update`, `chat`, `match_update`, `leaderboard_update`) |
| `POST /api/matches/:id/predictions` | Bearer | `{ innings, over, bucket }` (`"0-5"`, `"6-10"`, `"11+"`), locked once over starts, unique per over |
| `GET /api/matches/:id/leaderboard` | Public | Sorted leaderboard of fans and total points |
| `POST /api/matches/:id/chat` | Bearer | `{ text }` → WS `chat` broadcast; `429` rate limit, `422` AI moderation |
| `POST /api/matches/:id/ask` | Public | `{ question }` → `{ answer }` strictly grounded in SQLite stats |
| `POST /api/matches/:id/simulate` | Admin | Triggers an immediate simulated ball (`401` unauth, `403` fan) |

---

## Architecture Notes

### 1. How a reconnecting fan gets missed balls without gaps or duplicates

The server and client coordinate around a monotonically increasing integer `seq` per match (never reset across innings or demo match loops):

1. On reconnect, the client opens `/ws?matchId=demo&since=<lastSeq>`.
2. **Subscribe before query**: In `ws_hub.py`, the server registers the client's bounded in-memory queue *before* running the SQLite catch-up query. Any live balls emitted during the DB read are buffered safely in the queue instead of dropped.
3. **Replay from DB**: The server fetches every persisted ball with `seq > since` ordered `ASC`, sends them first, and advances `last_sent_seq`.
4. **Deduplicate & flush**: The server drains the buffered queue, dropping any `ball` event with `seq <= last_sent_seq` (which was already replayed from SQLite), then sends any newer buffered balls and non-ball events (`chat`, `commentary_update`).
5. **Client-side safety net**: The React `useMatchSocket` hook + `App.jsx` also maintain a `Set` of seen `seq` IDs so even overlapping network frames never create duplicate feed cards.

### 2. How we stop the AI from inventing stats

For `POST /api/matches/:id/ask`, the LLM never queries the database or relies on parametric cricket knowledge:

1. Python (`cricket.compute_grounded_stats_for_ai`) computes **exact, deterministic facts** directly from SQLite (`total_runs`, `wickets`, `legal_balls`, `overs`, `run_rate`, `top_scorer`, `top_wicket_taker`, `batters`, `bowlers`, `innings_summary`, and `recent_balls`).
2. Only that compact JSON snapshot is passed to Gemini, wrapped in a strict instruction: *never invent, estimate, or extrapolate numbers; refuse politely if the JSON does not contain the answer*.
3. For ball commentary (`generate_ball_commentary`), only the single delivery JSON is sent (no match totals or history), keeping commentary strictly scoped to that ball.
4. When `GEMINI_API_KEY` is absent or rate-limited, a deterministic Python fallback answers directly from the exact JSON and explicitly refuses out-of-scope questions (e.g. weather, salaries, future winners).
5. The frontend exposes an expandable **"Verify grounded stats snapshot"** panel beneath every answer so fans can audit the exact JSON numbers used.

### 3. What breaks first at 100,000 fans and how to scale it

At 100,000 concurrent fans, the current single-process SQLite + `gthread` design hits bottlenecks in this order:

1. **In-process WebSocket fan-out & thread limits**: One Python process holding 100k `gthread` sockets exhausts OS threads, memory, and GIL throughput during broadcast bursts (`ball` + `commentary_update` + `chat`).
   - *Fix*: Run stateless async WebSocket edge gateways (e.g. FastAPI/uvicorn, Node/uWebSockets, or Go) across many pods behind a load balancer, connected via **Redis Pub/Sub** (or NATS/Kafka) so the simulator publishes once and every gateway fans out locally to its attached sockets.
2. **SQLite write/read contention & reconnect storms**: If a brief blip disconnects 50k clients at once, simultaneous `SELECT * FROM balls WHERE seq > ?` queries overwhelm a single SQLite file (plus single-writer lock contention between the simulator, predictions, and chat inserts).
   - *Fix*: Move to **PostgreSQL** with **read replicas** for catch-up reads/leaderboards, cache hot ball ranges and match snapshots in **Redis** (`ZRANGEBYSCORE` / sorted set keyed by `seq`), and use **exponential backoff with random jitter** on client reconnects (already implemented in `useMatchSocket.js`) to prevent thundering herds.
3. **In-memory chat rate limiter & AI API limits**: Per-process `_chat_timestamps` breaks across multiple horizontal workers, and calling Gemini synchronously per chat message would hit LLM latency/quota caps.
   - *Fix*: Move sliding-window rate limiting to **Redis** (`INCR` + TTL / Lua script), keep a fast local profanity/classifier gate in front of async LLM moderation, and batch/cache match commentary via a queue.
4. **CDN & Edge Caching for Read Endpoints**: `/api/matches`, `/api/matches/:id/leaderboard`, and immutable historical `/balls` ranges should sit behind a CDN/edge cache with 1–2 second TTLs and `Cache-Control` headers.
