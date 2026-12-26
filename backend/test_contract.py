"""
Automated API & WebSocket contract test suite for Krikbuzz Live.

Usage:
  1. Against a running server:
       BASE_URL=http://127.0.0.1:5000 python test_contract.py
  2. Self-contained (starts an isolated temp-DB server automatically):
       python test_contract.py
"""

import json
import os
import sys
import tempfile
import threading
import time
import uuid

import requests

try:
    import websocket
except ImportError:
    websocket = None


BASE_URL = os.getenv("BASE_URL", "").rstrip("/")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@krikbuzz.live")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@12345")


def _start_embedded_server():
    """Start Flask app in a background thread against an isolated temporary SQLite DB."""
    tmpdir = tempfile.mkdtemp(prefix="krikbuzz_test_")
    db_path = os.path.join(tmpdir, "test_krikbuzz.db")
    os.environ["DB_PATH"] = db_path
    os.environ["AUTO_SIMULATE"] = "false"
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["ADMIN_EMAIL"] = ADMIN_EMAIL
    os.environ["ADMIN_PASSWORD"] = ADMIN_PASSWORD

    # Import app after env vars are configured
    backend_dir = os.path.dirname(os.path.abspath(__file__))
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)

    import importlib
    import config
    import db
    import cricket
    import ai_service
    import ws_hub
    import simulator
    import app as app_module

    importlib.reload(config)
    importlib.reload(db)
    importlib.reload(cricket)
    importlib.reload(ai_service)
    importlib.reload(ws_hub)
    importlib.reload(simulator)
    importlib.reload(app_module)

    port = 5055
    url = f"http://127.0.0.1:{port}"

    def run():
        app_module.app.run(
            host="127.0.0.1",
            port=port,
            debug=False,
            threaded=True,
            use_reloader=False,
        )

    thread = threading.Thread(target=run, daemon=True)
    thread.start()

    for _ in range(40):
        try:
            r = requests.get(f"{url}/api/health", timeout=1)
            if r.status_code == 200:
                return url
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("Embedded test server failed to start in time.")


def _auth_headers(token: str):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _ws_url(base_url: str, path_and_query: str) -> str:
    if base_url.startswith("https://"):
        return "wss://" + base_url[len("https://"):] + path_and_query
    if base_url.startswith("http://"):
        return "ws://" + base_url[len("http://"):] + path_and_query
    return base_url + path_and_query


def run_tests(base_url: str) -> None:
    print(f"Running Krikbuzz Live contract tests against {base_url}\n")

    # 1. Health check
    r = requests.get(f"{base_url}/api/health", timeout=5)
    assert r.status_code == 200, f"Health failed: {r.status_code} {r.text}"
    assert r.json() == {"status": "ok"}, f"Unexpected health body: {r.json()}"
    print("[PASS] 1. GET /api/health")

    # 2. Auth: signup (fan) + login (fan & admin)
    suffix = uuid.uuid4().hex[:8]
    fan_email = f"fan_{suffix}@example.com"
    fan_password = "Password@123"
    fan_name = f"Fan {suffix}"

    r = requests.post(
        f"{base_url}/api/auth/signup",
        json={"email": fan_email, "password": fan_password, "name": fan_name, "role": "admin"},
        timeout=5,
    )
    assert r.status_code == 201, f"Signup failed: {r.status_code} {r.text}"
    fan_data = r.json()
    assert "token" in fan_data and fan_data["user"]["role"] == "fan", (
        f"Signup must force role='fan' and return token: {fan_data}"
    )
    fan_token = fan_data["token"]

    r = requests.post(
        f"{base_url}/api/auth/login",
        json={"email": fan_email, "password": fan_password},
        timeout=5,
    )
    assert r.status_code == 200 and r.json()["user"]["email"] == fan_email
    fan_token = r.json()["token"]

    r = requests.post(
        f"{base_url}/api/auth/login",
        json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        timeout=5,
    )
    assert r.status_code == 200, f"Admin login failed: {r.status_code} {r.text}"
    assert r.json()["user"]["role"] == "admin"
    admin_token = r.json()["token"]
    print("[PASS] 2. Auth signup/login + role enforcement")

    # 3. Matches list must include id: "demo"
    r = requests.get(f"{base_url}/api/matches", timeout=5)
    assert r.status_code == 200, f"Matches failed: {r.status_code}"
    matches = r.json()
    assert isinstance(matches, list) and any(m["id"] == "demo" for m in matches), matches
    print("[PASS] 3. GET /api/matches includes 'demo'")

    # 4. Admin-only simulate (401 unauth, 403 fan, 201 admin)
    r = requests.post(f"{base_url}/api/matches/demo/simulate", timeout=5)
    assert r.status_code == 401, f"Expected 401 unauth simulate, got {r.status_code}"

    r = requests.post(
        f"{base_url}/api/matches/demo/simulate",
        headers=_auth_headers(fan_token),
        timeout=5,
    )
    assert r.status_code == 403, f"Expected 403 fan simulate, got {r.status_code}"

    seqs = []
    for _ in range(3):
        r = requests.post(
            f"{base_url}/api/matches/demo/simulate",
            headers=_auth_headers(admin_token),
            timeout=5,
        )
        assert r.status_code == 201, f"Admin simulate failed: {r.status_code} {r.text}"
        seqs.append(r.json()["ball"]["seq"])

    assert seqs == sorted(set(seqs)) and all(seqs[i] < seqs[i + 1] for i in range(len(seqs) - 1)), (
        f"Ball seqs not strictly increasing: {seqs}"
    )
    print(f"[PASS] 4. Admin-only simulate + strictly increasing seqs {seqs}")

    # 5. GET /api/matches/demo/balls?since=<seq>
    pivot = seqs[0]
    r = requests.get(f"{base_url}/api/matches/demo/balls?since={pivot}", timeout=5)
    assert r.status_code == 200
    balls = r.json()["balls"]
    returned_seqs = [b["seq"] for b in balls]
    assert all(s > pivot for s in returned_seqs), f"Got seq <= {pivot}: {returned_seqs}"
    assert returned_seqs == sorted(returned_seqs) and len(returned_seqs) >= 2
    print("[PASS] 5. GET /api/matches/demo/balls?since=<seq>")

    # 6. WebSocket reconnect replay + live streaming + deduplication
    if websocket is None:
        print("[SKIP] 6. WebSocket tests (websocket-client not installed)")
    else:
        replay_from = seqs[0]
        ws = websocket.create_connection(
            _ws_url(base_url, f"/ws?matchId=demo&since={replay_from}"),
            timeout=5,
        )
        try:
            seen_ball_seqs = []
            # Expect missed balls (seqs[1], seqs[2])
            deadline = time.time() + 3.0
            while len(seen_ball_seqs) < 2 and time.time() < deadline:
                msg = json.loads(ws.recv())
                if msg.get("type") == "ball":
                    seen_ball_seqs.append(msg["seq"])

            assert seqs[1] in seen_ball_seqs and seqs[2] in seen_ball_seqs, (
                f"Missed replay balls: expected {seqs[1:]}, got {seen_ball_seqs}"
            )
            assert len(seen_ball_seqs) == len(set(seen_ball_seqs)), (
                f"Duplicate balls received on replay: {seen_ball_seqs}"
            )

            # Trigger a live ball and confirm delivery within < 1 second
            t0 = time.time()
            sim_res = requests.post(
                f"{base_url}/api/matches/demo/simulate",
                headers=_auth_headers(admin_token),
                timeout=5,
            )
            live_seq = sim_res.json()["ball"]["seq"]
            got_live = False
            got_commentary = False
            deadline = time.time() + 3.0
            while time.time() < deadline and not got_live:
                msg = json.loads(ws.recv())
                if msg.get("type") == "ball":
                    assert msg["seq"] not in seen_ball_seqs, f"Duplicate live seq {msg['seq']}"
                    seen_ball_seqs.append(msg["seq"])
                    if msg["seq"] == live_seq:
                        elapsed = time.time() - t0
                        assert elapsed < 1.5, f"Live ball took too long: {elapsed:.2f}s"
                        got_live = True
                elif msg.get("type") == "commentary_update" and msg.get("seq") == live_seq:
                    got_commentary = True

            assert got_live, f"Did not receive live ball seq={live_seq}"

            # Check async commentary update arrives shortly after
            deadline = time.time() + 4.0
            while time.time() < deadline and not got_commentary:
                msg = json.loads(ws.recv())
                if msg.get("type") == "commentary_update" and msg.get("seq") == live_seq:
                    got_commentary = True

            assert got_commentary, f"Did not receive async commentary_update for seq={live_seq}"
        finally:
            ws.close()
        print("[PASS] 6. WebSocket reconnect replay, dedupe, live ball, & commentary_update")

    # 7. Predictions: locking, valid bucket, no double-prediction, auto-scoring + leaderboard
    match_now = requests.get(f"{base_url}/api/matches/demo", timeout=5).json()
    curr_innings = match_now["innings"]
    curr_over = match_now["current_over"]
    next_open = match_now["next_open_over"]

    # Unauthenticated must fail 401
    r = requests.post(
        f"{base_url}/api/matches/demo/predictions",
        json={"innings": curr_innings, "over": next_open or curr_over, "bucket": "6-10"},
        timeout=5,
    )
    assert r.status_code == 401

    # Invalid bucket must fail 400
    r = requests.post(
        f"{base_url}/api/matches/demo/predictions",
        headers=_auth_headers(fan_token),
        json={"innings": curr_innings, "over": next_open or curr_over, "bucket": "100+"},
        timeout=5,
    )
    assert r.status_code == 400

    # Current started over must be locked (409)
    r = requests.post(
        f"{base_url}/api/matches/demo/predictions",
        headers=_auth_headers(fan_token),
        json={"innings": curr_innings, "over": curr_over, "bucket": "6-10"},
        timeout=5,
    )
    assert r.status_code == 409, f"Expected locked over 409, got {r.status_code}: {r.text}"

    # Valid prediction for next open over
    assert next_open is not None, "Expected an open over for prediction testing"
    r = requests.post(
        f"{base_url}/api/matches/demo/predictions",
        headers=_auth_headers(fan_token),
        json={"innings": curr_innings, "over": next_open, "bucket": "6-10"},
        timeout=5,
    )
    assert r.status_code == 201, f"Prediction create failed: {r.status_code} {r.text}"

    # Double prediction for same (match, user, innings, over) must fail 409
    r = requests.post(
        f"{base_url}/api/matches/demo/predictions",
        headers=_auth_headers(fan_token),
        json={"innings": curr_innings, "over": next_open, "bucket": "0-5"},
        timeout=5,
    )
    assert r.status_code == 409, f"Expected duplicate prediction 409, got {r.status_code}: {r.text}"

    # Simulate until target over completes and verify auto-scoring
    for _ in range(40):
        snap = requests.post(
            f"{base_url}/api/matches/demo/simulate",
            headers=_auth_headers(admin_token),
            timeout=5,
        ).json()["match"]
        if snap["innings"] > curr_innings or snap["completed_overs"] >= next_open:
            break

    my_preds = requests.get(
        f"{base_url}/api/matches/demo/predictions",
        headers=_auth_headers(fan_token),
        timeout=5,
    ).json()["predictions"]
    target_pred = next((p for p in my_preds if p["innings"] == curr_innings and p["over"] == next_open), None)
    assert target_pred is not None and target_pred["scored"] is True, f"Prediction not auto-scored: {my_preds}"
    assert target_pred["points"] in (0, 3, 10)

    r = requests.get(f"{base_url}/api/matches/demo/leaderboard", timeout=5)
    assert r.status_code == 200 and isinstance(r.json(), list)
    assert any(entry["name"] == fan_name for entry in r.json())
    print(f"[PASS] 7. Predictions lock/unique/auto-score ({target_pred['points']} pts) + Leaderboard")

    # 8. Chat: AI moderation (422) + rate limit (429)
    # Create a fresh fan so rate limit bucket starts clean
    chat_suffix = uuid.uuid4().hex[:8]
    chat_res = requests.post(
        f"{base_url}/api/auth/signup",
        json={"email": f"chatter_{chat_suffix}@example.com", "password": "Password@123", "name": "Chatter"},
        timeout=5,
    )
    chat_token = chat_res.json()["token"]

    # Send abusive message -> 422
    r = requests.post(
        f"{base_url}/api/matches/demo/chat",
        headers=_auth_headers(chat_token),
        json={"text": "You are a fucking idiot loser"},
        timeout=5,
    )
    assert r.status_code == 422, f"Expected 422 moderation block, got {r.status_code}: {r.text}"

    # Send remaining allowed messages up to 5 total inside 10s (note: blocked msg already counted in limiter)
    # Test with a clean user for exact 5-then-429 check
    rl_suffix = uuid.uuid4().hex[:8]
    rl_token = requests.post(
        f"{base_url}/api/auth/signup",
        json={"email": f"rl_{rl_suffix}@example.com", "password": "Password@123", "name": "RateTester"},
        timeout=5,
    ).json()["token"]

    statuses = []
    for i in range(6):
        res = requests.post(
            f"{base_url}/api/matches/demo/chat",
            headers=_auth_headers(rl_token),
            json={"text": f"What a great shot #{i + 1}!"},
            timeout=5,
        )
        statuses.append(res.status_code)

    assert statuses[:5] == [201, 201, 201, 201, 201], f"Expected first 5 chat msgs 201, got {statuses}"
    assert statuses[5] == 429, f"Expected 6th chat msg 429, got {statuses}"
    print("[PASS] 8. Chat moderation (422) + rate limit (5 allowed, 6th -> 429)")

    # 9. Grounded Ask the Match
    r = requests.post(
        f"{base_url}/api/matches/demo/ask",
        json={"question": "What is the current run rate and score?"},
        timeout=5,
    )
    assert r.status_code == 200
    body = r.json()
    assert "answer" in body and isinstance(body["answer"], str) and len(body["answer"]) > 10
    assert str(body["stats"]["total_runs"]) in body["answer"] or str(body["stats"]["run_rate"]) in body["answer"]

    # Out-of-scope question must refuse instead of inventing
    r_oof = requests.post(
        f"{base_url}/api/matches/demo/ask",
        json={"question": "What is the exact weather temperature in Mumbai today?"},
        timeout=5,
    )
    assert r_oof.status_code == 200
    oof_ans = r_oof.json()["answer"].lower()
    assert any(w in oof_ans for w in ("not available", "only answer", "cannot", "does not")), (
        f"Expected grounded refusal for out-of-scope query, got: {r_oof.json()['answer']}"
    )
    print("[PASS] 9. POST /api/matches/demo/ask (strictly grounded + refuses unknown)")

    print("\nALL CONTRACT TESTS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    target_url = BASE_URL or _start_embedded_server()
    run_tests(target_url)
