from aiogram import BaseMiddleware
import logging
class ErrorMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        try: return await handler(event, data)
        except Exception:
            logging.exception("Unhandled update")
            try:
                from bot.services.v4 import notify_error
                if data.get('db') is not None and data.get('settings') is not None:
                    await data['db'].rollback()
                    await notify_error(data['bot'],data['db'],data['settings'],'handler_failed')
            except Exception: pass
            if hasattr(event, "answer"):
                try: await event.answer("Something went wrong. Please try again later.")
                except Exception: pass
