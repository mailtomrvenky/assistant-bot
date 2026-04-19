import json
from telegram import Update
from telegram.ext import ContextTypes

import database
import services.claude_service as claude_service
from handlers.capture import format_task_card


async def start_brainstorm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message.text

    session_id = await database.create_brainstorm_session()
    context.user_data["mode"] = "brainstorm"
    context.user_data["brainstorm_session_id"] = session_id
    context.user_data["brainstorm_history"] = []

    try:
        reply, should_save = await claude_service.brainstorm_turn([], message)
    except Exception as e:
        reply = "Ooh, exciting project! 🧠 Tell me more — what's the goal and rough scope?"
        should_save = False

    context.user_data["brainstorm_history"] = [
        {"role": "user", "content": message},
        {"role": "assistant", "content": reply},
    ]

    if should_save:
        await _save_project(update, context, reply)
    else:
        await update.message.reply_text(reply)


async def handle_brainstorm_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message.text
    history = context.user_data.get("brainstorm_history", [])
    session_id = context.user_data.get("brainstorm_session_id")

    if message.strip().lower() in {"cancel", "discard", "abort", "stop"}:
        if session_id:
            await database.update_brainstorm_session(session_id, json.dumps(history), "discarded")
        _clear_brainstorm(context)
        await update.message.reply_text("Brainstorm discarded. Just tell me a task or say 'what should I do today' anytime!")
        return

    try:
        reply, should_save = await claude_service.brainstorm_turn(history, message)
    except Exception as e:
        await update.message.reply_text(f"Something went wrong: {e}\nLet's continue — what were we discussing?")
        return

    history.append({"role": "user", "content": message})
    history.append({"role": "assistant", "content": reply})
    context.user_data["brainstorm_history"] = history

    if session_id:
        await database.update_brainstorm_session(session_id, json.dumps(history), "active")

    if should_save:
        await _save_project(update, context, reply)
    else:
        await update.message.reply_text(reply)


async def _save_project(update: Update, context: ContextTypes.DEFAULT_TYPE, claude_reply: str):
    history = context.user_data.get("brainstorm_history", [])
    session_id = context.user_data.get("brainstorm_session_id")

    try:
        # Try to extract JSON from the reply first, then re-crystallize if needed
        try:
            from services.claude_service import _extract_json
            plan = _extract_json(claude_reply)
        except (ValueError, Exception):
            plan = await claude_service.crystallize_project(history)
    except Exception as e:
        _clear_brainstorm(context)
        await update.message.reply_text(
            f"I had trouble structuring the plan. Try rephrasing your project goal and I'll plan it again! ({e})"
        )
        return

    # Save project to DB
    project_id = await database.create_project(plan["title"], plan.get("description", ""))
    total_tasks = 0
    first_task = None

    for i, phase in enumerate(plan.get("phases", [])):
        phase_id = await database.add_project_phase(project_id, phase["title"], i)
        for task_data in phase.get("tasks", []):
            task_id = await database.add_task(
                title=task_data["title"],
                category=task_data.get("category", "Project"),
                effort=task_data.get("effort", "medium"),
                urgency=task_data.get("urgency", "medium"),
                deadline=None,
                is_someday=False,
                raw_input=f"[Project: {plan['title']}] {task_data['title']}",
                project_id=project_id,
            )
            total_tasks += 1
            if first_task is None:
                first_task = {**task_data, "id": task_id}

    phase_count = len(plan.get("phases", []))
    summary = (
        f"Perfect! Created project 🏗\n"
        f"*{plan['title']}* — {phase_count} phase{'s' if phase_count != 1 else ''}, {total_tasks} task{'s' if total_tasks != 1 else ''}\n"
    )

    if first_task:
        context.user_data["last_task_id"] = first_task["id"]
        card = format_task_card(first_task)
        summary += f"\nFirst task dropped into your flow:\n{card}\n\nReady to start?"

    if session_id:
        await database.update_brainstorm_session(session_id, json.dumps(history), "saved")

    _clear_brainstorm(context)
    await update.message.reply_text(summary, parse_mode="Markdown")


def _clear_brainstorm(context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("mode", None)
    context.user_data.pop("brainstorm_history", None)
    context.user_data.pop("brainstorm_session_id", None)
