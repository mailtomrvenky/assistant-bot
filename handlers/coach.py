import re
from telegram import Update
from telegram.ext import ContextTypes

import database
import services.claude_service as claude_service


_TIME_PATTERNS = [
    (r"(\d+)\s*hour", lambda m: f"{m.group(1)} hour{'s' if int(m.group(1)) > 1 else ''}"),
    (r"(\d+)\s*min", lambda m: f"{m.group(1)} minutes"),
    (r"half.?hour|30\s*min", lambda _: "30 minutes"),
    (r"quick|short", lambda _: "30 minutes"),
    (r"all day|whole day|full day", lambda _: "all day"),
]

_ENERGY_PATTERNS = [
    (r"low energy|tired|exhausted|drained|not feeling", "low"),
    (r"high energy|energized|fresh|motivated|pumped", "high"),
    (r"medium|moderate|okay|ok|fine", "medium"),
]


def _extract_context(message: str) -> dict:
    lower = message.lower()
    time_str = "unknown"
    for pattern, formatter in _TIME_PATTERNS:
        m = re.search(pattern, lower)
        if m:
            try:
                time_str = formatter(m)
            except TypeError:
                time_str = formatter(None)
            break

    energy = "medium"
    for pattern, level in _ENERGY_PATTERNS:
        if re.search(pattern, lower):
            energy = level
            break

    return {"time": time_str, "energy": energy}


async def handle_coach(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message.text
    user_context = _extract_context(message)

    if user_context["time"] == "unknown" and user_context["energy"] == "medium":
        # No context detected — ask
        context.user_data["mode"] = "awaiting_coach_context"
        await update.message.reply_text(
            "Happy to help! How much time do you have, and what's your energy level like? "
            "(e.g. '2 hours, low energy' or 'free all morning, feeling good')"
        )
        return

    tasks = await database.get_pending_tasks(limit=15)
    if not tasks:
        await update.message.reply_text(
            "No pending tasks! You're all caught up 🎉\n\nAdd some tasks by just describing them to me."
        )
        return

    # Track surfaced task IDs for completion flow
    context.user_data["surfaced_task_ids"] = [t["id"] for t in tasks[:3]]
    if tasks:
        context.user_data["last_task_id"] = tasks[0]["id"]

    try:
        reply = await claude_service.generate_daily_suggestions(tasks, user_context)
    except Exception as e:
        reply = _fallback_suggestions(tasks, user_context)

    await update.message.reply_text(reply)
    context.user_data["mode"] = "post_coach"


async def handle_coach_context(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle coach context reply (time + energy)."""
    message = update.message.text
    user_context = _extract_context(message)

    tasks = await database.get_pending_tasks(limit=15)
    if not tasks:
        context.user_data["mode"] = "normal"
        await update.message.reply_text("No pending tasks! You're all caught up 🎉")
        return

    context.user_data["surfaced_task_ids"] = [t["id"] for t in tasks[:3]]
    if tasks:
        context.user_data["last_task_id"] = tasks[0]["id"]

    try:
        reply = await claude_service.generate_daily_suggestions(tasks, user_context)
    except Exception:
        reply = _fallback_suggestions(tasks, user_context)

    await update.message.reply_text(reply)
    context.user_data["mode"] = "post_coach"


_DEFER_PATTERNS = [
    r"tomorrow", r"later", r"not today", r"not now", r"snooze",
    r"do it later", r"maybe later", r"next week", r"another day",
    r"not feeling", r"skip", r"pass",
]

_AFFIRM_PATTERNS = [
    r"\bok\b", r"\bokay\b", r"\bsure\b", r"\byes\b", r"\byep\b",
    r"let'?s (do|start|go)", r"let'?s tackle", r"sounds good",
    r"i('ll| will) do", r"i'?m on it", r"starting",
]


async def handle_post_coach(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle replies after coach suggestions are shown."""
    message = update.message.text.strip().lower()

    is_defer = any(re.search(p, message) for p in _DEFER_PATTERNS)
    is_affirm = any(re.search(p, message) for p in _AFFIRM_PATTERNS)

    if is_defer:
        context.user_data["mode"] = "normal"
        task_ids = context.user_data.pop("surfaced_task_ids", [])
        if task_ids:
            await database.snooze_tasks(task_ids)
        await update.message.reply_text(
            "No worries — I've pushed those tasks down the list. "
            "They'll resurface when you're ready. 👍\n\n"
            "Just message me when you want to tackle something!"
        )
        return

    if is_affirm:
        context.user_data["mode"] = "normal"
        task_id = context.user_data.get("last_task_id")
        if task_id:
            task = await database.get_task(task_id)
            if task:
                await database.update_task_surfaced(task_id)
                await update.message.reply_text(
                    f"Let's go! 🚀 Working on: *{task['title']}*\n\n"
                    "Say 'done' when you've finished it.",
                    parse_mode="Markdown",
                )
                return
        await update.message.reply_text("Great! Let's get started. Say 'done' when you finish a task.")
        return

    # Unclear reply — drop mode and re-run intent detection inline
    context.user_data["mode"] = "normal"
    try:
        intent = await claude_service.detect_intent(update.message.text.strip())
    except Exception:
        intent = "capture"

    if intent == "capture":
        from handlers.capture import handle_capture
        await handle_capture(update, context)
    elif intent == "completion":
        from handlers.completion import handle_completion
        await handle_completion(update, context)
    else:
        await update.message.reply_text(
            "Got it! Just let me know when you're ready to tackle your tasks, "
            "or describe a new one to add it."
        )


def _fallback_suggestions(tasks: list[dict], user_context: dict) -> str:
    top = tasks[:3]
    lines = [f"With {user_context['time']} and {user_context['energy']} energy, here's what I'd suggest:\n"]
    for i, t in enumerate(top, 1):
        lines.append(f"{i}. {t['title']} — {t['effort']} effort, {t['urgency']} urgency")
    lines.append("\nWant to start with the first one?")
    return "\n".join(lines)
