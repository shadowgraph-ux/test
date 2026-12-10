import asyncio, logging
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from config import Settings
from bot.database.session import Database, DatabaseMiddleware
from bot.services.rate_limit import RateLimiter
from bot.handlers import user, admin, reply, features, user4, admin4
from bot.middlewares.errors import ErrorMiddleware
from bot.services.maintenance import maintenance_loop
from contextlib import suppress
from bot.services.v4 import jobs_loop

async def main():
    logging.basicConfig(level=logging.INFO)
    settings=Settings.from_env(); db=Database(settings.database_url); await db.init()
    bot=Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    limiter=RateLimiter(settings.rate_limit_per_minute,settings.redis_url)
    dp=Dispatcher(storage=MemoryStorage()); dp.include_router(admin4.router); dp.include_router(admin.router); dp.include_router(user4.router); dp.include_router(reply.router); dp.include_router(features.router); dp.include_router(user.router)
    dp.update.middleware(DatabaseMiddleware(db.sessions))
    dp.message.middleware(ErrorMiddleware()); dp.callback_query.middleware(ErrorMiddleware())
    await bot.delete_webhook(drop_pending_updates=True)
    task=asyncio.create_task(maintenance_loop(db))
    jobs=asyncio.create_task(jobs_loop(bot,db,settings))
    try: await dp.start_polling(bot, settings=settings, limiter=limiter)
    finally:
        jobs.cancel()
        with suppress(asyncio.CancelledError): await jobs
        task.cancel()
        with suppress(asyncio.CancelledError): await task
        await db.close(); await bot.session.close()
if __name__ == "__main__": asyncio.run(main())
