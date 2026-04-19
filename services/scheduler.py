import datetime
import pytz
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from config import MORNING_NUDGE_TIME, TZ, TELEGRAM_CHAT_ID
import database
import services.claude_service as claude_service

_application = None
_scheduler = None


def set_application(app):
    global _application
    _application = app


async def morning_nudge_job():
    if _application is None or not TELEGRAM_CHAT_ID:
        return

    tasks = await database.get_pending_tasks(limit=20)
    if not tasks:
        await _application.bot.send_message(
            chat_id=TELEGRAM_CHAT_ID,
            text="Good morning Venkatesh! ☀️ No pending tasks — you're all caught up! 🎉",
        )
        return

    tz = pytz.timezone(TZ)
    now = datetime.datetime.now(tz)
    day_type = "weekend" if now.weekday() >= 5 else "weekday"

    try:
        briefing = await claude_service.generate_morning_briefing(tasks, day_type)
    except Exception as e:
        briefing = f"Good morning Venkatesh! ☀️ You have {len(tasks)} pending tasks. Have a great day!"

    await _application.bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=briefing)


def setup_scheduler(application):
    global _scheduler
    set_application(application)

    hour, minute = map(int, MORNING_NUDGE_TIME.split(":"))
    tz = pytz.timezone(TZ)

    _scheduler = AsyncIOScheduler(timezone=tz)
    _scheduler.add_job(
        morning_nudge_job,
        CronTrigger(hour=hour, minute=minute, timezone=tz),
        id="morning_nudge",
        replace_existing=True,
    )
    _scheduler.start()
    return _scheduler


def shutdown_scheduler():
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
