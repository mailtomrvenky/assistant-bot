import logging

from telegram import Update, BotCommand
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from config import TELEGRAM_BOT_TOKEN
import database
import services.claude_service as claude_service
import services.scheduler as scheduler
import handlers.capture as capture
import handlers.coach as coach
import handlers.project as project
import handlers.completion as completion
import handlers.tasks as tasks

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ── Command handlers ──────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Hey Venkatesh! 👋 I'm your personal task manager bot.\n\n"
        "Just tell me tasks in plain English and I'll organise them.\n\n"
        "Try:\n"
        "• Describe a task: \"Fix the bathroom tap\"\n"
        "• Ask for suggestions: \"What should I do today?\"\n"
        "• Plan a project: \"I want to set up a home server\"\n"
        "• Mark done: \"Done\" or \"Finished\"\n"
        "• Someday list: \"Show my someday list\"\n\n"
        "Commands: /tasks /find /someday /done /help"
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Here's what I can do:\n\n"
        "📥 *Capture tasks* — just describe any task naturally\n"
        "🧠 *Coach mode* — ask 'what should I do today?'\n"
        "🏗 *Project planning* — say 'help me plan...'\n"
        "✅ *Complete tasks* — say 'done' or 'finished'\n"
        "🌱 *Someday list* — say 'show my someday list'\n\n"
        "I pick up context from your messages — energy level, available time, urgency. "
        "Just talk to me naturally!\n\n"
        "/tasks — see all pending tasks (grouped by urgency)\n"
        "/tasks <category> — filter by category, e.g. /tasks work\n"
        "/find <keyword> — search tasks by keyword\n"
        "/projects — all active projects with progress\n"
        "/project <name> — tasks & progress for one project\n"
        "/someday — see someday list\n"
        "/done — mark last task done",
        parse_mode="Markdown",
    )


async def cmd_someday(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await completion.handle_someday(update, context)


async def cmd_done(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await completion.handle_completion(update, context)


# ── Main message router ───────────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return

    message = update.message.text.strip()
    mode = context.user_data.get("mode", "normal")

    # Brainstorm conversation
    if mode == "brainstorm":
        await project.handle_brainstorm_message(update, context)
        return

    # Correction flow
    if mode == "awaiting_correction":
        await capture.handle_correction(update, context)
        return

    # Coach context reply
    if mode == "awaiting_coach_context":
        context.user_data["mode"] = "normal"
        await coach.handle_coach_context(update, context)
        return

    # Post-coach conversational reply
    if mode == "post_coach":
        await coach.handle_post_coach(update, context)
        return

    # Effort feedback reply (after task completion)
    if mode == "awaiting_effort":
        await completion.handle_completion(update, context)
        return

    # Route by intent
    try:
        intent = await claude_service.detect_intent(message)
    except Exception:
        intent = "capture"

    logger.info("intent=%s message=%r", intent, message[:80])

    if intent == "capture":
        await capture.handle_capture(update, context)
    elif intent == "coach":
        await coach.handle_coach(update, context)
    elif intent == "project":
        await project.start_brainstorm(update, context)
    elif intent == "completion":
        await completion.handle_completion(update, context)
    elif intent == "someday":
        await completion.handle_someday(update, context)
    elif intent == "find":
        await tasks.handle_find_natural(update, context)
    else:
        await update.message.reply_text(
            "I'm not quite sure what you mean. Try:\n"
            "• Describing a task to add\n"
            "• Asking 'what should I do today?'\n"
            "• Saying 'help me plan <project>'\n"
            "• Saying 'done' when you finish something\n"
            "• /find <keyword> to search tasks"
        )


# ── Callback query handler ────────────────────────────────────────────────────

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = update.callback_query.data or ""
    if data.startswith("approve_") or data.startswith("correct_"):
        await capture.handle_capture_callback(update, context)


# ── Error handler ─────────────────────────────────────────────────────────────

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Unhandled exception", exc_info=context.error)
    if isinstance(update, Update) and update.message:
        await update.message.reply_text(
            "Something went wrong on my end. Please try again!"
        )


# ── Main ──────────────────────────────────────────────────────────────────────

async def post_init(application: Application):
    await database.init_db()
    scheduler.setup_scheduler(application)
    await application.bot.set_my_commands([
        BotCommand("start", "Welcome message and intro"),
        BotCommand("help", "Show available commands"),
        BotCommand("tasks", "List all pending tasks (grouped by urgency)"),
        BotCommand("find", "Search tasks by keyword"),
        BotCommand("projects", "List all active projects with progress"),
        BotCommand("project", "Show tasks for a specific project"),
        BotCommand("someday", "Show someday list"),
        BotCommand("done", "Mark last task as done"),
    ])


def main():
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set in .env")

    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    # Commands
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("tasks", tasks.handle_tasks_command))
    app.add_handler(CommandHandler("find", tasks.handle_find_command))
    app.add_handler(CommandHandler("projects", tasks.handle_projects_command))
    app.add_handler(CommandHandler("project", tasks.handle_project_command))
    app.add_handler(CommandHandler("someday", cmd_someday))
    app.add_handler(CommandHandler("done", cmd_done))

    # Inline keyboard callbacks
    app.add_handler(CallbackQueryHandler(handle_callback))

    # All text messages
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Global error handler
    app.add_error_handler(error_handler)

    logger.info("Bot starting...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
