"""Google Gemini AI helpers with safe deterministic fallbacks."""

import json
import logging
import re
from typing import Any, Dict, Tuple

from config import GEMINI_API_KEY, GEMINI_MODEL

logger = logging.getLogger(__name__)

_client = None
_client_initialized = False


def _get_gemini_client():
    global _client, _client_initialized
    if _client_initialized:
        return _client
    _client_initialized = True
    if not GEMINI_API_KEY:
        logger.info("GEMINI_API_KEY not set; using deterministic AI fallbacks.")
        return None
    try:
        from google import genai

        _client = genai.Client(api_key=GEMINI_API_KEY)
        return _client
    except Exception as exc:
        logger.warning("Failed to initialize google-genai client: %s", exc)
        return None


# Deterministic profanity/abuse filter (also runs even before/alongside Gemini)
_TOXIC_PATTERNS = [
    r"\bf+u+c+k+\w*\b",
    r"\bs+h+i+t+\w*\b",
    r"\bb+i+t+c+h+\w*\b",
    r"\ba+s+s+h+o+l+e+\w*\b",
    r"\bb+a+s+t+a+r+d+\w*\b",
    r"\bi+d+i+o+t+\w*\b",
    r"\bm+o+r+o+n+\w*\b",
    r"\bd+u+m+b+a+s+s+\w*\b",
    r"\bc+u+n+t+\w*\b",
    r"\bs+l+u+t+\w*\b",
    r"\bwhore\b",
    r"\bn+i+g+g+\w*\b",
    r"\bf+a+g+g+o+t+\w*\b",
    r"\bkill\s+yourself\b",
    r"\bkys\b",
    r"\bgo\s+die\b",
    r"\btrash\s+human\b",
    r"\bpiece\s+of\s+trash\b",
    r"\bshut\s+the\s+f\w*\s+up\b",
    r"\bloser\b",
    r"\bhate\s+you\s+all\b",
    r"\bscammer\b",
]
_COMPILED_TOXIC = [re.compile(p, re.IGNORECASE) for p in _TOXIC_PATTERNS]


def generate_ball_commentary(ball: Dict[str, Any]) -> str:
    """Generate a crisp 1-line cricket commentary strictly from the ball data."""
    client = _get_gemini_client()
    ball_summary = {
        "display_ball": ball.get("display_ball"),
        "bowler": ball.get("bowler"),
        "batter": ball.get("batter"),
        "runs_off_bat": ball.get("runs_off_bat"),
        "extra_runs": ball.get("extra_runs"),
        "total_runs": ball.get("total_runs"),
        "extra_type": ball.get("extra_type"),
        "is_wicket": ball.get("is_wicket"),
        "wicket_type": ball.get("wicket_type"),
    }

    if client is not None:
        prompt = (
            "You are a lively live cricket commentator. Write EXACTLY ONE short sentence "
            "(max 20 words) describing ONLY the single delivery in this JSON. "
            "Do NOT invent match totals, historical records, or events not in the JSON.\n"
            f"Ball JSON: {json.dumps(ball_summary)}"
        )
        try:
            resp = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
            text = (resp.text or "").strip().replace("\n", " ")
            if text:
                return text[:220]
        except Exception as exc:
            logger.warning("Gemini commentary fallback triggered: %s", exc)

    return _fallback_ball_commentary(ball_summary)


def _fallback_ball_commentary(ball: Dict[str, Any]) -> str:
    bowler = ball.get("bowler", "Bowler")
    batter = ball.get("batter", "Batter")
    runs_off_bat = int(ball.get("runs_off_bat") or 0)
    total_runs = int(ball.get("total_runs") or 0)
    extra_type = ball.get("extra_type")
    is_wicket = bool(ball.get("is_wicket"))
    wicket_type = ball.get("wicket_type") or "out"

    if is_wicket:
        return f"OUT! {bowler} strikes — {batter} is dismissed ({wicket_type})!"
    if extra_type == "wide":
        if total_runs > 1:
            return f"Wide down the leg side by {bowler}, {total_runs} extra runs conceded."
        return f"Wide ball from {bowler}, straying outside the line; 1 extra added."
    if extra_type == "no-ball":
        if runs_off_bat > 0:
            return f"No-ball from {bowler}! {batter} capitalizes for {runs_off_bat} off the bat ({total_runs} total)."
        return f"No-ball called against {bowler} for overstepping; 1 extra run."
    if extra_type == "leg-bye":
        return f"Off the pads of {batter} off {bowler}, they pick up {total_runs} leg-bye{'s' if total_runs != 1 else ''}."
    if extra_type == "bye":
        return f"Beaten past the bat by {bowler}, and they sneak {total_runs} bye{'s' if total_runs != 1 else ''}."
    if runs_off_bat == 6:
        return f"MAXIMUM! {batter} launches {bowler} high and handsome for SIX!"
    if runs_off_bat == 4:
        return f"FOUR! Crisp timing from {batter}, racing away off {bowler} to the fence."
    if runs_off_bat == 3:
        return f"Great placement by {batter} off {bowler}, they sprint back for three."
    if runs_off_bat == 2:
        return f"Driven into the gap by {batter} against {bowler}, comfortable two runs."
    if runs_off_bat == 1:
        return f"Neatly worked into the gap by {batter} off {bowler} for a single."
    return f"Dot ball — tight line from {bowler}, {batter} defends solidly."


def moderate_chat_message(text: str) -> Tuple[bool, str]:
    """Return (is_allowed, reason). Blocks abusive, toxic, or harassing messages."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False, "Message cannot be empty."

    # Deterministic check first (instant, zero latency, guaranteed fallback)
    for pattern in _COMPILED_TOXIC:
        if pattern.search(cleaned):
            return False, "Message blocked by moderation for abusive or toxic language."

    # Optional Gemini moderation check when API key is configured
    client = _get_gemini_client()
    if client is not None:
        prompt = (
            "You are a sports live-chat moderator. Decide if this fan message is SAFE or TOXIC. "
            "Mark TOXIC only for insults, profanity, hate speech, threats, harassment, or spam abuse. "
            "Normal cricket banter like 'What a shot!' or 'Come on bowlers!' is SAFE. "
            "Respond strictly with JSON: {\"allowed\": true, \"reason\": \"\"} or "
            "{\"allowed\": false, \"reason\": \"short reason\"}.\n"
            f"Message: {json.dumps(cleaned)}"
        )
        try:
            resp = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
            raw = (resp.text or "").strip()
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
                if not data.get("allowed", True):
                    reason = str(data.get("reason") or "Abusive or toxic message blocked by AI moderation.")
                    return False, reason
        except Exception as exc:
            logger.warning("Gemini moderation fallback triggered: %s", exc)

    return True, ""


def answer_match_question(question: str, stats: Dict[str, Any]) -> str:
    """Strictly grounded match Q&A using ONLY the pre-computed SQLite stats JSON."""
    q = (question or "").strip()
    if not q:
        return "Please ask a question about the current match."

    client = _get_gemini_client()
    if client is not None:
        prompt = (
            "You are the Krikbuzz Live stats assistant. Answer the user's question using ONLY "
            "the exact JSON facts provided below. "
            "STRICT RULES:\n"
            "1. Never invent, estimate, or extrapolate any numbers, players, weather, pitch details, "
            "historical records, or future outcomes.\n"
            "2. If the provided JSON does not contain the exact data needed to answer the question, "
            "politely refuse and state clearly that the live match data does not include that information.\n"
            "3. Keep your answer concise (1-3 sentences) and cite the exact numbers from the JSON.\n\n"
            f"MATCH STATS JSON:\n{json.dumps(stats, ensure_ascii=False)}\n\n"
            f"USER QUESTION: {q}"
        )
        try:
            resp = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
            text = (resp.text or "").strip()
            if text:
                return text
        except Exception as exc:
            logger.warning("Gemini Ask-the-Match fallback triggered: %s", exc)

    return _fallback_answer(q, stats)


def _fallback_answer(question: str, stats: Dict[str, Any]) -> str:
    q = question.lower()
    batting = stats.get("batting_team", "The batting team")
    bowling = stats.get("bowling_team", "The bowling team")
    runs = stats.get("total_runs", 0)
    wickets = stats.get("wickets", 0)
    overs = stats.get("overs", "0.0")
    legal_balls = stats.get("legal_balls", 0)
    run_rate = stats.get("run_rate", 0.0)
    top_scorer = stats.get("top_scorer")
    top_bowler = stats.get("top_wicket_taker")
    recent_balls = stats.get("recent_balls") or []
    target = stats.get("target")
    runs_needed = stats.get("runs_needed")
    balls_remaining = stats.get("balls_remaining")
    rrr = stats.get("required_run_rate")

    # Refuse questions clearly outside match JSON scope
    out_of_scope_terms = [
        "weather",
        "rain",
        "temperature",
        "pitch report",
        "audience",
        "crowd",
        "attendance",
        "umpire",
        "world cup",
        "career",
        "salary",
        "captain",
        "age",
        "birthday",
        "wife",
        "who will win",
        "predict who wins",
        "next match",
        "head to head",
        "yesterday",
        "last year",
    ]
    if any(term in q for term in out_of_scope_terms):
        return (
            "I can only answer questions using the live match data currently recorded in the "
            "database. That information is not available in the current match stats."
        )

    if any(k in q for k in ("top scorer", "highest scorer", "most runs", "leading run", "best batter", "best batsman")):
        if not top_scorer:
            return f"No batters have recorded runs yet in innings {stats.get('innings', 1)} ({batting} {runs}/{wickets} in {overs} overs)."
        return (
            f"The top scorer in the current innings is {top_scorer['name']} with "
            f"{top_scorer['runs']} runs off {top_scorer['balls']} balls "
            f"(SR {top_scorer['strike_rate']}, {top_scorer['fours']} fours, {top_scorer['sixes']} sixes)."
        )

    if any(k in q for k in ("wicket-taker", "wicket taker", "most wickets", "best bowler", "leading bowler", "who took")):
        if not top_bowler:
            return f"No bowlers have bowled yet in innings {stats.get('innings', 1)}."
        return (
            f"The leading bowler in the current innings is {top_bowler['name']} with "
            f"{top_bowler['wickets']} wicket(s) for {top_bowler['runs']} runs in "
            f"{top_bowler['overs']} overs (economy {top_bowler['economy']})."
        )

    if "run rate" in q or "crr" in q or "rrr" in q:
        if target is not None and "required" in q:
            return (
                f"The required run rate is {rrr} ({runs_needed} runs needed off {balls_remaining} legal balls "
                f"to chase {target}). The current run rate is {run_rate}."
            )
        return (
            f"{batting}'s current run rate is {run_rate} ({runs} runs from {legal_balls} legal balls, "
            f"{overs} overs)."
        )

    if "target" in q or "need" in q or "chase" in q:
        if target is None:
            return (
                f"There is no target yet because this is the 1st innings. "
                f"{batting} are currently on {runs}/{wickets} in {overs} overs."
            )
        return (
            f"{batting} are chasing a target of {target}. They need {runs_needed} runs off "
            f"{balls_remaining} legal balls (required run rate {rrr})."
        )

    if "last ball" in q or "recent" in q or "latest" in q or "previous ball" in q:
        if not recent_balls:
            return "No deliveries have been recorded in the current match cycle yet."
        lb = recent_balls[-1]
        desc = f"{lb.get('over_ball', '')}: {lb['bowler']} to {lb['batter']} — "
        if lb["is_wicket"]:
            desc += f"WICKET ({lb['wicket_type']})."
        elif lb["extra_type"]:
            desc += f"{lb['total_runs']} run(s) ({lb['extra_type']})."
        else:
            desc += f"{lb['total_runs']} run(s)."
        return f"The latest delivery was {desc}"

    if any(k in q for k in ("six", "6s", "four", "4s", "boundar", "extra")):
        return (
            f"In innings {stats.get('innings', 1)}, {batting} have hit {stats.get('fours', 0)} fours "
            f"and {stats.get('sixes', 0)} sixes, with {stats.get('extras', 0)} extras."
        )

    if any(k in q for k in ("score", "wickets", "over", "status", "summary", "how is", "what is happening")):
        base = (
            f"{stats.get('match_title')}: {batting} are {runs}/{wickets} after {overs} overs "
            f"(run rate {run_rate}) against {bowling}."
        )
        if top_scorer:
            base += f" Top scorer: {top_scorer['name']} ({top_scorer['runs']} off {top_scorer['balls']})."
        if target is not None:
            base += f" Target: {target}, needing {runs_needed} off {balls_remaining} balls."
        return base

    # If the question mentions something we can't verify from our rule-based stats, refuse cleanly
    return (
        f"Based strictly on the current live match data ({batting} {runs}/{wickets} in {overs} overs, "
        f"run rate {run_rate}), I cannot answer that specific question because the exact information "
        f"is not present in the recorded match stats."
    )
