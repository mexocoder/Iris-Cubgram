import asyncio
import logging
import sys

from aiohttp import web, ClientSession
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message

import config
import database
from handlers import routers
from utils import CoreMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bot")


async def health(request):
    return web.Response(text="Bot is alive", status=200)


async def run_web_server():
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", config.PORT)
    await site.start()
    logger.info(f"web server listening on 0.0.0.0:{config.PORT}")
    await asyncio.Event().wait()


async def keep_alive_ping():
    if not config.RENDER_EXTERNAL_URL:
        return
    async with ClientSession() as session:
        while True:
            await asyncio.sleep(600)
            try:
                async with session.get(config.RENDER_EXTERNAL_URL, timeout=30) as resp:
                    logger.info(f"keep-alive ping: {resp.status}")
            except Exception as e:
                logger.warning(f"keep-alive ping failed: {e}")


async def cmd_start(message: Message):
    await message.reply(
        "👋 Привет! Я бот-чат-менеджер.\n"
        "Добавь меня в группу с правами администратора, затем создатель группы должен написать «! привязать»."
    )


async def main():
    if not config.BOT_TOKEN:
        logger.error("BOT_TOKEN is not set")
        sys.exit(1)

    await database.init_db()

    session = None
    if config.TELEGRAM_API_BASE:
        session = AiohttpSession(api=TelegramAPIServer.from_base(config.TELEGRAM_API_BASE))

    bot = Bot(token=config.BOT_TOKEN, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.message.register(cmd_start, CommandStart())
    dp.message.outer_middleware(CoreMiddleware())
    for r in routers:
        dp.include_router(r)

    try:
        await asyncio.gather(
            dp.start_polling(bot),
            run_web_server(),
            keep_alive_ping(),
        )
    finally:
        await database.close_db()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
