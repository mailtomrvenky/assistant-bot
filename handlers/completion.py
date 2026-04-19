from __future__ import annotations

import re
import datetime
from telegram import Update
from telegram.ext import ContextTypes

import database
from handlers.capture import format_task_card


_MINUTES_PATTERNS = [
    (r"(\d+)\s*hour", lambda m: int(m.group(1)) * 60),
    (r"(\d+)\s*min", lambda m: int(m.group(1))),
    (r"half.?hour|30\s*min", lambda _: 30),
    (r"quick|5\s*min", lambda _: 5),
    (r"(\d+)h", lambda m: int(m.group(1)) * 60),
]


def _parse_duration(text: str) -> int | None:
    lower = text.lower()
    for pattern, extractor in _MINUTES_PATTERNS:
        m = re.search(pattern, lower)
        if m:
            try:
                return extractor(m)
            except (TypeError, ValueError):
                return extractor(None)
    return None


def _time_since(dt_str: str) -> str:
    try:
        created = datetime.datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        now = datetime.datetime.now(datetime.timezone.utc)
        days = (now - created).days
        if days == 0:
            return "added today"
        if days == 1:
            return "added yesterday"
        if days < 7:
            return f"added {days} days ago"
        weeks = days // 7
        return f"added {weeks} week{'s' if weeks > 1 else ''} ago"
    except Exception:
        return ""


async def handle_completion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message.text.strip()

    # Check if this is an effort reply (e.g. "30 mins", "2 hours")
    if context.user_data.get("awaiting_effort"):
        task_id = context.user_data.pop("awaiting_effort")
        context.user_data.pop("mode", None)
        effort_mins = _parse_duration(message)
        await database.mark_task_done(task_id, effort_mins)
        thanks = f"Thanks! Logged{f' ({effort_mins} mins)' if effort_mins else ''}. " if effort_mins else ""
        await _surface_next(update, context, prefix=thanks)
        return

    task_id = context.user_data.get("last_task_id")
    if not task_id:
        # No tracked task — ask
        tasks = await database.get_pending_tasks(limit=5)
        if not tasks:
            await update.message.reply_text("No pending tasks to mark done! You're all caught up 🎉")
            return
        # Mark the most recently surfaced one
        task_id = tasks[0]["id"]

    task = await database.get_task(task_id)
    if not task:
        await update.message.reply_text("Couldn't find that task. Which one did you finish?")
        return

    await database.mark_task_done(task_id)

    time_note = _time_since(task.get("created_at", ""))
    ack = f"Nice work! ✅ *{task['title']}* done"
    if time_note:
        ack += f" ({time_note})"

    context.user_data.pop("last_task_id", None)
    context.user_data["awaiting_effort"] = task_id
    context.user_data["mode"] = "awaiting_effort"

    next_tasks = await database.get_pending_tasks(limit=3)
    next_msg = ""
    if next_tasks:
        next_task = next_tasks[0]
        context.user_data["last_task_id"] = next_task["id"]
        await database.update_task_surfaced(next_task["id"])
        card = format_task_card(next_task)
        next_msg = f"\n\nNext up:\n{card}"

    await update.message.reply_text(
        f"{ack} 🎉{next_msg}\n\nHow long did that take? (or just reply to skip)",
        parse_mode="Markdown",
    )


async def _surface_next(update: Update, context: ContextTypes.DEFAULT_TYPE, prefix: str = ""):
    tasks = await database.get_pending_tasks(limit=3)
    if not tasks:
        await update.message.reply_text(f"{prefix}No more pending tasks — all caught up! 🎉")
        return
    task = tasks[0]
    context.user_data["last_task_id"] = task["id"]
    await database.update_task_surfaced(task["id"])
    card = format_task_card(task)
    await update.message.reply_text(f"{prefix}Next up:\n{card}\n\nWant to tackle this?")


async def handle_someday(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tasks = await database.get_someday_tasks()
    if not tasks:
        await update.message.reply_text(
            "Your someday list is empty! Add items by describing them with 'someday' or 'eventually' — "
            "e.g. 'someday I want to learn Rust'"
        )
        return

    lines = ["Here are your someday ideas 🌱\n"]
    for t in tasks:
        age = _time_since(t.get("created_at", ""))
        age_note = f" — {age}" if age else ""
        lines.append(f"• {t['title']}{age_note}")

    lines.append("\nWant to act on any of these now?")
    await update.message.reply_text("\n".join(lines))


async def handle_skip_effort(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """User replied to skip effort tracking."""
    context.user_data.pop("awaiting_effort", None)
    context.user_data.pop("mode", None)
    await _surface_next(update, context)
