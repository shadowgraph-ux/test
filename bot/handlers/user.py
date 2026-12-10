from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from bot.keyboards.common import admin_keyboard, consent_keyboard, recipient_keyboard, language_keyboard, menu_keyboard, back_keyboard
from bot.services.forwarding import forward_anonymously, copy_to_moderation_channel
from bot.services.repository import delete_user_data, set_consent, upsert_user, get_language, set_language, get_user
from bot.utils.i18n import tr, LANG_PROMPT
from bot.services.features import alias_id, blocked, preferences, option
from bot.services.v4 import channel_id, silent, notify_error
from bot.database.models import PersonalLink
from bot.services.v4 import enabled
from bot.database.models import HumanVerification
from bot.keyboards.common import markup, button, compose_keyboard
import secrets
from datetime import datetime, timedelta
from bot.handlers.features import personal_link
router=Router()
router.message.filter(F.chat.type=='private')
router.callback_query.filter(F.message.chat.type=='private')

async def home(message, user, lang, state, db, edit=False):
    send = message.edit_text if edit and message.text is not None else message.answer
    if user.is_banned:
        return await send(tr(lang,'blocked'))
    if not user.consented:
        return await send(tr(lang,'consent')+tr(lang,'privacy'),reply_markup=consent_keyboard(lang))
    data=await state.get_data()
    if data.get('anon_target') or data.get('reply_target'):
        return await send(tr(lang,'target'),reply_markup=compose_keyboard(lang))
    import html
    welcome=await option(db,'welcome_'+lang,'')
    return await send(tr(lang,'menu')+('\n\n'+html.escape(welcome) if welcome else ''),reply_markup=menu_keyboard(lang))

@router.message(CommandStart())
async def start(message: Message, db, state):
    user=await upsert_user(db,message.from_user)
    await state.clear()
    parts=(message.text or '').split(maxsplit=1)
    arg=parts[1] if len(parts)>1 else ''
    if arg.isdigit() and 0<int(arg)<2**63 and int(arg)!=user.id:
        await state.update_data(anon_target=int(arg))
    if arg.startswith('l_') and await enabled(db,'links'):
        link=await db.get(PersonalLink,arg[2:])
        if link and link.user_id!=user.id: await state.update_data(anon_target=link.user_id)
    if arg.startswith('a_'):
        target=await alias_id(db,arg[2:])
        if target and target!=user.id: await state.update_data(anon_target=target)
    lang=await get_language(db,user.id)
    if not lang:
        return await message.answer(LANG_PROMPT,reply_markup=language_keyboard())
    await home(message,user,lang,state,db)

@router.message(Command('language'))
async def language(message):
    await message.answer(LANG_PROMPT,reply_markup=language_keyboard())

@router.callback_query(F.data.in_({'lang:ru','lang:en','lang:uk'}))
async def choose_language(call: CallbackQuery, db, state):
    user=await upsert_user(db,call.from_user)
    lang=call.data.split(':')[1]
    await set_language(db,user.id,lang)
    await call.answer()
    await home(call.message,user,lang,state,db,edit=True)

@router.callback_query(F.data.in_({'consent:yes','consent:no'}))
async def consent(call: CallbackQuery, db, state):
    user=await upsert_user(db,call.from_user)
    lang=await get_language(db,user.id)
    await call.answer()
    if not lang:
        return await (call.message.edit_text if call.message.text is not None else call.message.answer)(LANG_PROMPT,reply_markup=language_keyboard())
    yes=call.data=='consent:yes'
    await set_consent(db,user.id,yes)
    if yes:
        user=await get_user(db,user.id)
        await home(call.message,user,lang,state,db,edit=True)
    else:
        await state.clear()
        await call.message.edit_text(tr(lang,'declined'))

async def link_text(bot, user_id, lang, db):
    return f"{tr(lang,'link')}\n{await personal_link(bot,db,user_id)}"

@router.callback_query(F.data.in_({'menu:link','menu:help','menu:language','menu:about','menu:privacy','menu:home'}))
async def menu(call: CallbackQuery, db, state, bot):
    user=await upsert_user(db,call.from_user)
    lang=await get_language(db,user.id)
    action=call.data.split(':')[1]
    await call.answer()
    if action=='language' or not lang:
        return await (call.message.edit_text if call.message.text is not None else call.message.answer)(LANG_PROMPT,reply_markup=language_keyboard())
    if action=='home':
        await state.clear()
        return await home(call.message,user,lang,state,db,edit=True)
    if action=='link' and (not user.consented or user.is_banned):
        return await home(call.message,user,lang,state,db,edit=True)
    text=await link_text(bot,user.id,lang,db) if action=='link' else tr(lang,action)
    await call.message.edit_text(text,reply_markup=back_keyboard(lang))

@router.message(Command('link'))
async def link(message, bot, db, state):
    user=await upsert_user(db,message.from_user)
    lang=await get_language(db,user.id)
    if not lang:
        return await message.answer(LANG_PROMPT,reply_markup=language_keyboard())
    if not user.consented or user.is_banned:
        return await home(message,user,lang,state,db)
    await message.answer(await link_text(bot,user.id,lang,db),reply_markup=back_keyboard(lang))

@router.message(Command('privacy'))
async def privacy(message,db):
    lang=await get_language(db,message.from_user.id) or 'en'
    await message.answer(tr(lang,'privacy'),reply_markup=back_keyboard(lang))

@router.message(Command('delete_my_data'))
async def delete_data(message,db,state):
    lang=await get_language(db,message.from_user.id) or 'en'
    await delete_user_data(db,message.from_user.id)
    await state.clear()
    await message.answer(tr(lang,'deleted'))

@router.callback_query(F.data.startswith('human:'))
async def captcha(call, db, state):
    user=await get_user(db,call.from_user.id); data=await state.get_data(); lang=await get_language(db,call.from_user.id) or 'en'
    if not user or not user.consented or user.is_banned: return await call.answer(tr(lang,'restricted'),show_alert=True)
    parts=call.data.split(':')
    if len(parts)!=3 or parts[1]!=data.get('captcha_nonce') or parts[2]!=str(data.get('captcha_answer')):
        return await call.answer('❌',show_alert=True)
    await db.merge(HumanVerification(user_id=user.id)); await db.commit()
    await state.update_data(captcha_nonce=None,captcha_answer=None)
    await call.answer('✅'); await call.message.answer({'ru':'✅ Проверка пройдена. Отправь сообщение ещё раз.','en':'✅ Verified. Send your message again.','uk':'✅ Перевірку пройдено. Надішли повідомлення ще раз.'}[lang],reply_markup=back_keyboard(lang))

@router.callback_query(F.data.startswith('channel_ok:'))
async def channel_consent(call, db, state, settings):
    user = await get_user(db, call.from_user.id)
    lang = await get_language(db, call.from_user.id) or 'en'
    data = await state.get_data()
    target = data.get('reply_target') or data.get('anon_target')
    cid = await channel_id(db, settings)
    nonce = data.get('channel_nonce')
    if not user or not user.consented or user.is_banned or not target or not cid or not nonce or data.get('channel_notice_id')!=cid or call.data != f'channel_ok:{nonce}':
        return await call.answer(tr(lang,'expired'), show_alert=True)
    await state.update_data(channel_consent=(target, cid), channel_nonce=None)
    await call.answer('✅')
    await call.message.edit_text(tr(lang,'channel_ready'), reply_markup=compose_keyboard(lang))

@router.message()
async def incoming(message,db,bot,limiter,settings,state):
    user=await upsert_user(db,message.from_user)
    lang=await get_language(db,user.id)
    if not lang:
        return await message.answer(LANG_PROMPT,reply_markup=language_keyboard())
    if user.is_banned: return await message.answer(tr(lang,'blocked'))
    if not user.consented: return await home(message,user,lang,state,db)
    if not await limiter.allowed(user.id): return await message.answer(tr(lang,'rate'))
    data=await state.get_data()
    target=data.get('reply_target') or data.get('anon_target')
    if not target: return await message.answer(tr(lang,'no_target'),reply_markup=menu_keyboard(lang))
    if target==user.id: return await message.answer(tr(lang,'self'))
    cid=await channel_id(db, settings)
    if cid and tuple(data.get('channel_consent') or ()) != (target, cid):
        nonce = secrets.token_hex(8)
        await state.update_data(channel_nonce=nonce,channel_notice_id=cid)
        return await message.answer(tr(lang,'channel_notice'), reply_markup=markup([button(tr(lang,'channel_accept'),f'channel_ok:{nonce}')], [button(tr(lang,'back_btn'),'menu:home')]))
    if await option(db,'captcha','0')=='1' and not await db.get(HumanVerification,user.id):
        a,b=secrets.randbelow(8)+1,secrets.randbelow(8)+1
        values=[a+b,a+b+1,a+b+2]; secrets.SystemRandom().shuffle(values)
        nonce=secrets.token_hex(4)
        await state.update_data(captcha_answer=a+b,captcha_nonce=nonce)
        return await message.answer(f'🛡 {a} + {b} = ?',reply_markup=markup([button(str(v),f'human:{nonce}:{v}') for v in values]))
    recipient=await get_user(db,target)
    if not recipient or not recipient.consented or recipient.is_banned or await blocked(db,target,user.id):
        return await message.answer(tr(lang,'failed'))
    if await option(db,'maintenance','0')=='1' and user.id!=settings.admin_id:
        return await message.answer(tr(lang,'restricted'))
    words=(await option(db,'blocked_words','')).split(',')
    body=(message.text or message.caption or '').casefold()
    if any(w.strip().casefold() in body for w in words if w.strip()):
        return await message.answer(tr(lang,'restricted'))
    try:
        log=await forward_anonymously(bot,db,message,target,data.get('reply_to_log_id'))
    except Exception:
        return await message.answer(tr(lang,'failed'))
    if not log: return await message.answer(tr(lang,'unsupported'))
    await state.clear()
    if cid:
        if not await copy_to_moderation_channel(bot, message, cid):
            await notify_error(bot,db,settings,"moderation_copy_failed")
    await message.answer(tr(lang,'sent'),reply_markup=menu_keyboard(lang))
    recipient_lang=await get_language(db,target) or 'en'
    pref=await preferences(db,target)
    notice=tr(recipient_lang,'received')
    if pref.theme=='neon': notice='✨ '+notice+' ✨'
    elif pref.theme=='minimal': notice=notice.replace('📩 ','')
    try: await bot.send_message(target,notice,reply_markup=recipient_keyboard(log.id,recipient_lang),disable_notification=await silent(db,target))
    except Exception: pass
    if settings.admin_id:
        try: await bot.send_message(settings.admin_id,admin_card(log),reply_markup=admin_keyboard(log.sender_id))
        except Exception: pass

def admin_card(log):
    import html
    profile = " ".join(x for x in (log.sender_first_name, log.sender_last_name) if x) or "-"
    username = f"@{log.sender_username}" if log.sender_username else "-"
    body = log.caption if log.caption is not None else log.text
    return (f"<b>Message #{log.id}</b>\nSender: <a href=\"tg://user?id={log.sender_id}\">{html.escape(profile)}</a> "
            f"({html.escape(username)}, lang={html.escape(log.sender_language_code or '-')})\n"
            f"Timestamp: {log.created_at} UTC\nTelegram message ID: {log.telegram_message_id}\n"
            f"Recipient: {log.recipient_id}\nType: {html.escape(log.content_type)}\n"
            f"Caption/text: {html.escape((body or '[no text]')[:3000])}\n"
            f"Thread ID: {log.message_thread_id or '-'}; Reply-to message ID: {log.reply_to_message_id or '-'}; "
            f"Reply-to log ID: {log.reply_to_log_id or '-'}")
