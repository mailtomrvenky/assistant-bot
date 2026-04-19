import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
MORNING_NUDGE_TIME = os.getenv("MORNING_NUDGE_TIME", "08:00")
TZ = os.getenv("TZ", "Asia/Kolkata")
DB_PATH = os.getenv("DB_PATH", "tasks.db")
MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-4-7")
