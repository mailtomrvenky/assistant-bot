import json
import re
import anthropic
from config import ANTHROPIC_API_KEY, MODEL
from prompts.system_prompts import (
    TASK_PARSER,
    DAILY_COACH,
    BRAINSTORM,
    MORNING_COACH,
    INTENT_DETECTOR,
)

_client = anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)

_SAVE_TRIGGERS = {
    "save this", "looks good", "let's go", "lets go", "done planning",
    "save it", "go ahead", "perfect", "that's it", "save",
}


def _extract_json(text: str) -> dict:
    text = text.strip()
    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Extract from code block
    match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", text)
    if match:
        return json.loads(match.group(1))
    # Extract first {...} block
    match = re.search(r"\{[\s\S]+\}", text)
    if match:
        return json.loads(match.group(0))
    raise ValueError(f"No valid JSON found in response: {text[:200]}")


async def parse_task(raw_input: str) -> dict:
    response = await _client.messages.create(
        model=MODEL,
        max_tokens=512,
        system=[{"type": "text", "text": TASK_PARSER, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": raw_input}],
    )
    text = next(b.text for b in response.content if b.type == "text")
    data = _extract_json(text)
    # Normalise fields
    data.setdefault("title", raw_input[:60])
    data.setdefault("category", "General")
    data["effort"] = data.get("effort", "medium").lower()
    data["urgency"] = data.get("urgency", "medium").lower()
    data["is_someday"] = bool(data.get("is_someday", False))
    data["deadline"] = data.get("deadline") or None
    if data["effort"] not in ("low", "medium", "high"):
        data["effort"] = "medium"
    if data["urgency"] not in ("low", "medium", "high"):
        data["urgency"] = "medium"
    return data


async def generate_daily_suggestions(tasks: list[dict], context: dict) -> str:
    task_list = "\n".join(
        f"- [{t['id']}] {t['title']} | {t['category']} | effort:{t['effort']} | urgency:{t['urgency']}"
        + (f" | deadline:{t['deadline']}" if t.get("deadline") else "")
        + (f" | pending since {t['created_at'][:10]}" if t.get("created_at") else "")
        for t in tasks
    )
    user_msg = (
        f"Pending tasks:\n{task_list}\n\n"
        f"Available time: {context.get('time', 'unknown')}\n"
        f"Energy level: {context.get('energy', 'unknown')}"
    )
    response = await _client.messages.create(
        model=MODEL,
        max_tokens=600,
        system=[{"type": "text", "text": DAILY_COACH, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user_msg}],
    )
    return next(b.text for b in response.content if b.type == "text")


async def brainstorm_turn(conversation_history: list[dict], user_message: str) -> tuple[str, bool]:
    """Returns (assistant_reply, should_save)."""
    should_save = any(t in user_message.lower() for t in _SAVE_TRIGGERS)

    messages = conversation_history + [{"role": "user", "content": user_message}]
    response = await _client.messages.create(
        model=MODEL,
        max_tokens=1024,
        system=[{"type": "text", "text": BRAINSTORM, "cache_control": {"type": "ephemeral"}}],
        messages=messages,
    )
    reply = next(b.text for b in response.content if b.type == "text")
    # Detect save even if model produced JSON without explicit trigger
    if not should_save:
        try:
            _extract_json(reply)
            should_save = True
        except (ValueError, json.JSONDecodeError):
            pass
    return reply, should_save


async def crystallize_project(conversation_history: list[dict]) -> dict:
    messages = conversation_history + [
        {
            "role": "user",
            "content": (
                "Save this. Please output the complete project plan as JSON with title, "
                "description, and phases (each phase has title and tasks array with title, "
                "effort, urgency, category)."
            ),
        }
    ]
    response = await _client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=[{"type": "text", "text": BRAINSTORM, "cache_control": {"type": "ephemeral"}}],
        messages=messages,
    )
    text = next(b.text for b in response.content if b.type == "text")
    return _extract_json(text)


async def generate_morning_briefing(tasks: list[dict], day_type: str) -> str:
    task_list = "\n".join(
        f"- {t['title']} | {t['category']} | effort:{t['effort']} | urgency:{t['urgency']}"
        + (f" | deadline:{t['deadline']}" if t.get("deadline") else "")
        for t in tasks[:15]
    )
    count = len(tasks)
    user_msg = (
        f"Day type: {day_type}\n"
        f"Total pending tasks: {count}\n\n"
        f"Task list:\n{task_list}"
    )
    response = await _client.messages.create(
        model=MODEL,
        max_tokens=600,
        system=[{"type": "text", "text": MORNING_COACH, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user_msg}],
    )
    return next(b.text for b in response.content if b.type == "text")


_KEYWORD_INTENTS = {
    "project": [
        "i want to ", "help me plan", "let's plan", "lets plan",
        "help me build", "help me create", "help me design", "plan a ",
    ],
    "coach": [
        "what should i", "suggest something", "what can i do",
        "what's pending", "whats pending", "pending tasks", "low energy",
        "high energy", "free time", "what to work", "what next",
        "what should i work", "recommend", "how should i spend",
    ],
    "completion": [
        "done", "finished", "completed", "all done", "this is fine", "got it done",
    ],
    "someday": [
        "someday", "someday list", "long term", "long-term", "future tasks",
    ],
    "find": [
        "find task", "search task", "search for", "find my", "look for",
        "show tasks about", "tasks about", "tasks with",
    ],
}


async def detect_intent(message: str) -> str:
    lower = message.lower().strip()
    for intent, keywords in _KEYWORD_INTENTS.items():
        if any(lower.startswith(k) or (f" {k}" in f" {lower}") for k in keywords):
            return intent

    # Fall back to Claude for ambiguous messages
    prompt = INTENT_DETECTOR.format(message=message)
    response = await _client.messages.create(
        model=MODEL,
        max_tokens=16,
        messages=[{"role": "user", "content": prompt}],
    )
    intent = next(b.text for b in response.content if b.type == "text").strip().lower()
    valid = {"capture", "coach", "project", "completion", "someday", "find", "unknown"}
    return intent if intent in valid else "capture"
