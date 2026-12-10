import html, io, re
from urllib.parse import quote
from aiogram import Router, F
from aiogram.types import CallbackQuery, BufferedInputFile, InlineKeyboardButton
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from bot.database.models import MessageLog, InboxState, UserBlock, Report, User
from bot.services.features import preferences, inbox_state
from bot.services.repository import get_language, get_user
from bot.keyboards.common import button, markup, back_keyboard, recipient_keyboard
from bot.utils.i18n import tr
router=Router()
router.message.filter(F.chat.type=='private')
router.callback_query.filter(F.message.chat.type=='private')
class FeatureState(StatesGroup):
    alias=State()

async def personal_link(bot, db, uid):
    pref=await preferences(db,uid)
    payload='a_'+pref.alias if pref.alias else str(uid)
    return f'https://t.me/{(await bot.get_me()).username}?start={payload}'

async def show(call, text, kb):
    await call.message.answer(text, reply_markup=kb)

@router.callback_query(F.data.startswith('v2:'))
async def features(call: CallbackQuery, db, bot, state, settings):
    uid=call.from_user.id; lang=await get_language(db,uid) or 'en'; user=await get_user(db,uid)
    if not user or not user.consented or user.is_banned:
        return await call.answer(tr(lang,'restricted'),show_alert=True)
    parts=call.data.split(':'); action=parts[1]; pref=await preferences(db,uid)
    back=[button(tr(lang,'back'),'menu:home')]
    def b(k): return button(tr(lang,k),'v2:'+k)
    await call.answer()
    if action=='profile':
        name=html.escape(call.from_user.full_name)
        return await show(call,f'<b>{tr(lang,"profile")}</b>\n{name}\nID: {uid}\n👑 УС',markup(back))
    if action in ('settings','safety'):
        return await show(call,tr(lang,'disclosure') if action=='safety' else tr(lang,'settings'),markup([b('alias'),b('notify')],[b('theme'),b('blocks')],back))
    if action=='share':
        link=await personal_link(bot,db,uid)
        return await show(call,html.escape(link),markup([InlineKeyboardButton(text=tr(lang,'share'),url='https://t.me/share/url?url='+quote(link,safe=''))],back))
    if action=='qr':
        import qrcode
        buf=io.BytesIO(); qrcode.make(await personal_link(bot,db,uid)).save(buf,format='PNG')
        return await call.message.answer_photo(BufferedInputFile(buf.getvalue(),filename='link.png'),reply_markup=markup(back))
    if action=='alias':
        await state.clear(); await state.set_state(FeatureState.alias)
        return await show(call,tr(lang,'alias_prompt'),markup(back))
    if action=='notify':
        pref.notifications=not pref.notifications; await db.commit()
        return await show(call,tr(lang,'notify')+': '+tr(lang,'on' if pref.notifications else 'off'),markup(back))
    if action=='theme':
        return await show(call,tr(lang,'theme_prompt'),markup([button('📩 Classic','v2:style:classic'),button('✨ Neon','v2:style:neon')],[button('🌙 Minimal','v2:style:minimal')],back))
    if action=='style' and len(parts)==3 and parts[2] in ('classic','neon','minimal'):
        pref.theme=parts[2]; await db.commit(); return await show(call,tr(lang,'done'),markup(back))
    if action in ('inbox','archive'):
        page=int(parts[2]) if len(parts)==3 and parts[2].isdigit() else 0
        query=select(MessageLog,InboxState).outerjoin(InboxState,(InboxState.log_id==MessageLog.id)&(InboxState.user_id==uid)).where(MessageLog.recipient_id==uid,MessageLog.deleted.is_(False))
        query=query.where(InboxState.archived.is_(True) if action=='archive' else (InboxState.archived.is_(False)|InboxState.archived.is_(None)))
        rows=(await db.execute(query.order_by(MessageLog.id.desc()).offset(page*8).limit(9))).all()
        buttons=[]
        for log, st in rows[:8]:
            body=(log.text or log.caption or log.content_type).replace('\n',' ')[:35]
            buttons.append([button(f'#{log.id} {body}',f'v2:view:{log.id}')])
        nav=[]
        if page: nav.append(button('◀',f'v2:{action}:{page-1}'))
        if len(rows)>8: nav.append(button('▶',f'v2:{action}:{page+1}'))
        if nav: buttons.append(nav)
        return await show(call,tr(lang,action) if rows else tr(lang,'empty'),markup(*buttons,back))
    if action=='blocks':
        rows=(await db.scalars(select(UserBlock).where(UserBlock.owner_id==uid))).all()
        # Never disclose sender Telegram IDs to recipients.
        # callback data is visible to some clients: replace raw sender ID with a recipient-owned message ID.
        buttons=[]
        for i,r in enumerate(rows[:30]):
            lid=await db.scalar(select(MessageLog.id).where(MessageLog.sender_id==r.blocked_id,MessageLog.recipient_id==uid).limit(1))
            if lid: buttons.append([button(f'🔓 #{i+1}',f'v2:unblock:{lid}')])
        return await show(call,tr(lang,'blocks') if buttons else tr(lang,'empty'),markup(*buttons,back))
    if len(parts)<3 or not parts[2].isdigit(): return
    lid=int(parts[2]); log=await db.get(MessageLog,lid)
    if not log or log.recipient_id!=uid or log.deleted: return await show(call,tr(lang,'expired'),markup(back))
    st=await inbox_state(db,uid,lid)
    if action=='view':
        body=html.escape((log.text or log.caption or tr(lang,'no_content'))[:3000]); kb=recipient_keyboard(lid,lang).inline_keyboard
        if st.archived: kb[1][1]=button(tr(lang,'restore'),f'v2:restore:{lid}')
        return await show(call,f'#{lid} · {log.created_at}\n{body}\n{st.reaction or ""}',markup(*kb,back))
    if action in ('archive_it','restore'):
        st.archived=action=='archive_it'; await db.commit()
    elif action=='react':
        return await show(call,tr(lang,'react'),markup([button(e,f'v2:emoji:{lid}:{i}') for i,e in enumerate(['❤️','👍','😂','😢','🔥'])],back))
    elif action=='emoji' and len(parts)==4 and parts[3] in '01234' and len(parts[3])==1:
        st.reaction=['❤️','👍','😂','😢','🔥'][int(parts[3])]; await db.commit()
        sender=await get_user(db,log.sender_id)
        if sender and sender.consented and not sender.is_banned and (await preferences(db,sender.id)).notifications:
            from bot.services.v4 import silent
            try: await bot.send_message(sender.id,st.reaction,disable_notification=await silent(db,sender.id))
            except Exception: pass
    elif action=='block':
        await db.merge(UserBlock(owner_id=uid,blocked_id=log.sender_id)); await db.commit()
    elif action=='unblock':
        row=await db.get(UserBlock,(uid,log.sender_id))
        if row: await db.delete(row); await db.commit()
    elif action=='report':
        exists=await db.scalar(select(Report.id).where(Report.reporter_id==uid,Report.log_id==lid))
        if not exists:
            db.add(Report(reporter_id=uid,log_id=lid)); await db.commit()
            if settings.admin_id:
                try: await bot.send_message(settings.admin_id,f'⚠️ Жалоба на сообщение #{lid}. /admin')
                except Exception: pass
    else: return
    await show(call,tr(lang,'done'),markup(back))

@router.message(FeatureState.alias, F.text, ~F.text.startswith("/"))
async def alias_input(message, db, state):
    uid=message.from_user.id; lang=await get_language(db,uid) or 'en'; user=await get_user(db,uid)
    if not user or not user.consented or user.is_banned: return await state.clear()
    if message.text.startswith('/'): return await message.answer(tr(lang,'alias_prompt'),reply_markup=back_keyboard(lang))
    alias=message.text.strip().lower()
    if not re.fullmatch('[a-z0-9_]{3,24}',alias): return await message.answer(tr(lang,'alias_bad'))
    pref=await preferences(db,uid); pref.alias=alias
    try: await db.commit()
    except IntegrityError:
        await db.rollback(); return await message.answer(tr(lang,'alias_bad'))
    await state.clear(); await message.answer(tr(lang,'done'),reply_markup=back_keyboard(lang))
