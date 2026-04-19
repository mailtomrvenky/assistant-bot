from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import database
import services.claude_service as claude_service


_EFFORT_EMOJI = {"low": "🟢", "medium": "🟡", "high": "🔴"}
_URGENCY_EMOJI = {"low": "⬇️", "medium": "➡️", "high": "⬆️"}


def format_task_card(task: dict) -> str:
    effort_e = _EFFORT_EMOJI.get(task.get("effort", "medium"), "⚪")
    urgency_e = _URGENCY_EMOJI.get(task.get("urgency", "medium"), "")
    line = f"📌 {task['title']}\n"
    line += f"🏷 {task.get('category', 'General')} | {effort_e} {task.get('effort', 'medium').title()} effort"
    if task.get("urgency") == "high":
        line += f" | {urgency_e} Urgent"
    if task.get("deadline"):
        line += f"\n⏰ {task['deadline']}"
    return line


async def handle_capture(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = update.message.text

    try:
        parsed = await claude_service.parse_task(raw)
    except Exception as e:
        await update.message.reply_text(
            f"Sorry, I couldn't parse that task. Please try rephrasing! (Error: {e})"
        )
        return

    task_id = await database.add_task(
        title=parsed["title"],
        category=parsed.get("category", "General"),
        effort=parsed.get("effort", "medium"),
        urgency=parsed.get("urgency", "medium"),
        deadline=parsed.get("deadline"),
        is_someday=parsed.get("is_someday", False),
        raw_input=raw,
    )

    context.user_data["last_task_id"] = task_id
    context.user_data["last_task_parsed"] = parsed

    card = format_task_card(parsed)
    someday_note = "\n🌱 Added to your someday list." if parsed.get("is_someday") else ""

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Looks good", callback_data=f"approve_{task_id}"),
            InlineKeyboardButton("✏️ Correct", callback_data=f"correct_{task_id}"),
        ]
    ])

    await update.message.reply_text(
        f"Got it! Added ✅\n\n{card}{someday_note}\n\nAnything to correct?",
        reply_markup=keyboard,
    )


async def handle_capture_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data
    if data.startswith("approve_"):
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("Great, task saved! Keep it up 💪")

    elif data.startswith("correct_"):
        task_id = int(data.split("_")[1])
        context.user_data["correcting_task_id"] = task_id
        context.user_data["mode"] = "awaiting_correction"
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text(
            "What needs fixing? Tell me the correct details (e.g. 'actually it's high effort, Work category')."
        )


async def handle_correction(update: Update, context: ContextTypes.DEFAULT_TYPE):
    correction_text = update.message.text
    task_id = context.user_data.get("correcting_task_id")

    if not task_id:
        context.user_data["mode"] = "normal"
        await update.message.reply_text("Hmm, I lost track of which task to correct. Could you re-add it?")
        return

    original = context.user_data.get("last_task_parsed", {})
    combined = f"Original: {original.get('title', '')}. Correction: {correction_text}"

    try:
        parsed = await claude_service.parse_task(combined)
    except Exception:
        context.user_data["mode"] = "normal"
        await update.message.reply_text("Couldn't parse the correction. Task kept as is.")
        return

    await database.update_task(
        task_id,
        title=parsed["title"],
        category=parsed.get("category", original.get("category", "General")),
        effort=parsed.get("effort", original.get("effort", "medium")),
        urgency=parsed.get("urgency", original.get("urgency", "medium")),
        deadline=parsed.get("deadline", original.get("deadline")),
    )

    context.user_data["last_task_parsed"] = parsed
    context.user_data["mode"] = "normal"

    card = format_task_card(parsed)
    await update.message.reply_text(f"Updated! ✅\n\n{card}")
