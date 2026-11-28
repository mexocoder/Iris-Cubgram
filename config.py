import os

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PORT = int(os.getenv("PORT", "8080"))
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip()
TELEGRAM_API_BASE = os.getenv("TELEGRAM_API_BASE", "").strip()
DB_PATH = os.getenv("DB_PATH", "bot.db")
