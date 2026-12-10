import re
from aiogram import Router, F
from aiogram.types import CallbackQuery
from bot.database.models import MessageLog
from bot.services.repository import get_language, get_user
from bot.utils.i18n import tr
from bot.keyboards.common import compose_keyboard

router = Router()
router.callback_query.filter(F.message.chat.type=="private")

@router.callback_query(F.data.startswith("reply:"))
async def reply_start(call: CallbackQuery, state, db):
    if not re.fullmatch(r"reply:[0-9]+", call.data):
        await call.answer("Invalid reply", show_alert=True)
        return
    log_id = int(call.data.split(":", 1)[1])
    log = await db.get(MessageLog, log_id)
    lang = await get_language(db, call.from_user.id) or 'en'
    user=await get_user(db,call.from_user.id)
    if not user or not user.consented or user.is_banned or not log or log.recipient_id != call.from_user.id or log.deleted:
        await call.answer(tr(lang,'expired'), show_alert=True)
        return
    await state.clear()
    await state.update_data(reply_target=log.sender_id, reply_to_log_id=log.id)
    await call.answer()
    await call.message.answer(tr(lang,'reply'),reply_markup=compose_keyboard(lang))
