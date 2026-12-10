import html, json, secrets
from datetime import datetime, timedelta
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from sqlalchemy import select, func, update
from bot.database.models import User, SavedMessage, MessageLog, PersonalLink, QuietHours, OutgoingJob
from bot.services.repository import get_language, get_user
from bot.services.v4 import enabled, channel_id, valid_delivery
from bot.services.v4_rules import parse_clock, parse_poll
from bot.keyboards.common import button, markup, back_keyboard
from bot.utils.i18n import tr
router=Router(); router.message.filter(F.chat.type=='private'); router.callback_query.filter(F.message.chat.type=='private')
class Input(StatesGroup): value=State()

LABELS={
 'ru': ['⭐ Избранное','📌 Закреплённые','⏰ Отложенные','🔎 Поиск','📝 Черновики','🔗 Мои ссылки','📊 Опрос','🔕 Тихий режим','🧩 Дополнительно','➕ Создать','❌ Отмена','✅ Подтвердить','🗑 Удалить','📤 Отправить'],
 'en': ['⭐ Favorites','📌 Pinned','⏰ Scheduled','🔎 Search','📝 Drafts','🔗 My links','📊 Poll','🔕 Quiet hours','🧩 More','➕ Create','❌ Cancel','✅ Confirm','🗑 Delete','📤 Send'],
 'uk': ['⭐ Обране','📌 Закріплені','⏰ Відкладені','🔎 Пошук','📝 Чернетки','🔗 Мої посилання','📊 Опитування','🔕 Тихий режим','🧩 Додатково','➕ Створити','❌ Скасувати','✅ Підтвердити','🗑 Видалити','📤 Надіслати']}
KEYS=['favorites','pins','schedule','search','draft','links','poll','quiet','home','create','cancel','confirm','delete','send']
def l(lang,k): return LABELS.get(lang,LABELS['en'])[KEYS.index(k)]
def txt(lang,ru,en,uk): return {'ru':ru,'en':en,'uk':uk}.get(lang,en)
def kb(lang,*rows): return markup(*rows,[button(l(lang,'home'),'u4:home')],[button(tr(lang,'back_btn'),'menu:home')])
def B(lang,k,action): return button(l(lang,k),'u4:'+action)
async def access(db,uid):
    user=await get_user(db,uid); lang=await get_language(db,uid) or 'en'
    return bool(user and user.consented and not user.is_banned),lang
async def home(message,db,lang):
    rows=[]
    for module,actions in [('saved',['favorites','pins']),('schedule',['schedule']),('search',['search']),('draft',['draft']),('links',['links']),('poll',['poll']),('quiet',['quiet'])]:
        if await enabled(db,module): rows.append([B(lang,x,x) for x in actions])
    await message.answer(l(lang,'home'),reply_markup=markup(*rows,[button(tr(lang,'back_btn'),'menu:home')]))
async def list_jobs(message,db,uid,lang,kind):
    statuses=['draft'] if kind=='draft' else ['confirm','queued','sending','sent','failed','uncertain','cancelled']
    rows=(await db.scalars(select(OutgoingJob).where(OutgoingJob.sender_id==uid,OutgoingJob.status.in_(statuses)).order_by(OutgoingJob.id.desc()).limit(12))).all()
    buttons=[]
    for j in rows:
        body=json.loads(j.payload).get('text','')[:24].replace('\n',' ')
        buttons.append([button(f'#{j.id} {j.status} {j.due_at:%d.%m %H:%M} {body}',f'u4:job:{j.id}')])
    await message.answer(l(lang,kind)+' (UTC)\n'+txt(lang,'Создание: открой чужую ссылку или нажми «Ответить».','To create: open another user’s link or tap Reply.','Для створення відкрий чуже посилання або натисни «Відповісти».')+'\n/draft text\n/schedule 60 text\n/poll Question | A | B',reply_markup=kb(lang,*buttons))

@router.callback_query(F.data.startswith('u4:'))
async def callbacks(call,db,state,bot,settings):
    uid=call.from_user.id; ok,lang=await access(db,uid)
    if not ok: return await call.answer(tr(lang,'restricted'),show_alert=True)
    parts=call.data.split(':'); action=parts[1]; arg=parts[2] if len(parts)==3 else ''
    module={'favorites':'saved','pins':'saved','favorite':'saved','pin':'saved','newlink':'links','dellink':'links','quietoff':'quiet'}.get(action,action)
    if module in ('saved','schedule','search','draft','links','poll','quiet') and not await enabled(db,module): return await call.answer(tr(lang,'restricted'),show_alert=True)
    await call.answer(); m=call.message
    if action=='home': await state.clear(); return await home(m,db,lang)
    if action in ('favorite','pin') and arg.isdigit():
        log=await db.get(MessageLog,int(arg))
        if not log or log.deleted or log.recipient_id!=uid: return await m.answer(tr(lang,'expired'))
        row=await db.get(SavedMessage,(uid,log.id))
        if not row: row=SavedMessage(user_id=uid,log_id=log.id,favorite=False,pinned=False); db.add(row)
        field='favorite' if action=='favorite' else 'pinned'; setattr(row,field,not getattr(row,field)); await db.commit()
        return await m.answer(('✅ ' if getattr(row,field) else '❎ ')+l(lang,'favorites' if action=='favorite' else 'pins'))
    if action in ('favorites','pins'):
        rows=(await db.scalars(select(MessageLog).join(SavedMessage,SavedMessage.log_id==MessageLog.id).where(SavedMessage.user_id==uid,MessageLog.recipient_id==uid,MessageLog.deleted.is_(False),(SavedMessage.favorite if action=='favorites' else SavedMessage.pinned).is_(True)).order_by(MessageLog.id.desc()).limit(30))).all()
        return await m.answer(l(lang,action) if rows else tr(lang,'empty'),reply_markup=kb(lang,*[[button(f'#{x.id} {(x.text or x.caption or x.content_type)[:35]}',f'v2:view:{x.id}')] for x in rows]))
    if action in ('draft','schedule'): return await list_jobs(m,db,uid,lang,action)
    if action in ('job','queue','canceljob','senddraft') and arg.isdigit():
        j=await db.get(OutgoingJob,int(arg))
        if not j or j.sender_id!=uid: return await m.answer(tr(lang,'expired'))
        payload=json.loads(j.payload); mod=payload.get('module','schedule')
        if action=='job':
            rows=[]
            if j.status=='draft': rows.append([B(lang,'send',f'senddraft:{j.id}')])
            if j.status=='confirm': rows.append([B(lang,'confirm',f'queue:{j.id}')])
            if j.status in ('queued','confirm','draft'): rows.append([B(lang,'cancel',f'canceljob:{j.id}')])
            return await m.answer(f'#{j.id} · {j.status}\n{j.due_at:%d.%m.%Y %H:%M} UTC\n'+html.escape(payload.get('text','')),reply_markup=kb(lang,*rows))
        if action=='canceljob':
            await db.execute(update(OutgoingJob).where(OutgoingJob.id==j.id,OutgoingJob.sender_id==uid,OutgoingJob.status.in_(['queued','confirm','draft'])).values(status='cancelled',payload='{}')); await db.commit(); return await m.answer(tr(lang,'done'))
        if not await enabled(db,mod): return await m.answer(tr(lang,'restricted'))
        if action=='senddraft' and j.status=='draft':
            j.status='confirm'; j.due_at=datetime.utcnow(); j.channel_id=await channel_id(db,settings); await db.commit(); return await confirmation(m,j,lang)
        if action=='queue' and j.status=='confirm':
            if j.channel_id!=await channel_id(db,settings): return await m.answer(txt(lang,'Канал изменён. Создай сообщение заново.','Channel changed. Recreate this message.','Канал змінено. Створи повідомлення знову.'))
            if not await valid_delivery(db,uid,j.recipient_id,settings,payload['text'],j.reply_log_id): return await m.answer(tr(lang,'restricted'))
            await db.execute(update(OutgoingJob).where(OutgoingJob.id==j.id,OutgoingJob.status=='confirm').values(status='queued')); await db.commit(); return await m.answer(tr(lang,'done'))
        return await m.answer(tr(lang,'expired'))
    if action=='links':
        rows=(await db.scalars(select(PersonalLink).where(PersonalLink.user_id==uid).order_by(PersonalLink.label))).all(); username=(await bot.get_me()).username
        text='\n'.join(f'{html.escape(x.label)}: https://t.me/{username}?start=l_{x.token}' for x in rows)
        return await m.answer(l(lang,'links')+'\n'+text,reply_markup=kb(lang,[B(lang,'create','newlink')],*[[button('🗑 '+x.label,f'u4:dellink:{x.token}')] for x in rows]))
    if action=='dellink':
        row=await db.get(PersonalLink,arg)
        if row and row.user_id==uid: await db.delete(row); await db.commit()
        return await m.answer(tr(lang,'done'))
    if action=='quietoff':
        await state.clear()
        row=await db.get(QuietHours,uid)
        if row: await db.delete(row); await db.commit()
        return await m.answer(tr(lang,'done'))
    if action in ('newlink','search','quiet'):
        await state.clear(); await state.set_state(Input.value); await state.set_data({'v4_input':action})
        prompt={'newlink':txt(lang,'Название ссылки (до 60 символов).','Link label (up to 60 characters).','Назва посилання (до 60 символів).'),'search':txt(lang,'Введи текст для поиска во входящих.','Enter inbox search text.','Введи текст для пошуку у вхідних.'),'quiet':'UTC: HH:MM HH:MM · 22:00 07:00'}[action]
        if action=='quiet':
            row=await db.get(QuietHours,uid)
            if row: prompt+=f'\n{row.start//60:02}:{row.start%60:02} — {row.end//60:02}:{row.end%60:02}'
        return await m.answer(prompt,reply_markup=kb(lang,*([[button('🔔 OFF','u4:quietoff')]] if action=='quiet' else [])))
    if action=='compose' and arg in ('draft','schedule','poll'):
        data=await state.get_data()
        if not (data.get('reply_target') or data.get('anon_target')) or not await enabled(db,arg): return await m.answer(tr(lang,'no_target'))
        await state.set_state(Input.value); await state.update_data(v4_input='compose_'+arg)
        return await m.answer({'draft':txt(lang,'Введи текст черновика.','Enter draft text.','Введи текст чернетки.'),'schedule':txt(lang,'Введи минуты и текст, например: 60 Привет','Enter minutes and text, e.g. 60 Hello','Введи хвилини й текст, наприклад: 60 Привіт'),'poll':txt(lang,'Вопрос | Вариант 1 | Вариант 2','Question | Option 1 | Option 2','Питання | Варіант 1 | Варіант 2')}[arg],reply_markup=back_keyboard(lang))
    if action=='poll': return await m.answer('/poll Question | A | B\n'+txt(lang,'Открой ссылку получателя или ответь на сообщение, затем введи команду.','Open the recipient link or reply, then use the command.','Відкрий посилання одержувача або відповідь, потім введи команду.'),reply_markup=kb(lang))

@router.message(Input.value,F.text,~F.text.startswith('/'))
async def input_value(message,db,state,bot,settings,limiter):
    uid=message.from_user.id; ok,lang=await access(db,uid); action=(await state.get_data()).get('v4_input'); value=message.text.strip()
    if ok and action and action.startswith('compose_'):
        return await create_job(message,db,state,settings,limiter,uid,lang,action[8:],value)
    if not ok or not await enabled(db,'links' if action=='newlink' else action or ''): return await state.clear()
    if action=='newlink':
        if not 1<=len(value)<=60: return await message.answer('1–60')
        n=await db.scalar(select(func.count()).select_from(PersonalLink).where(PersonalLink.user_id==uid))
        if n>=10: return await message.answer('Max: 10')
        token=secrets.token_urlsafe(12); db.add(PersonalLink(token=token,user_id=uid,label=value)); await db.commit(); await message.answer(f'https://t.me/{(await bot.get_me()).username}?start=l_{token}')
    elif action=='quiet':
        try:
            a,b=map(parse_clock,value.split())
            if a==b: raise ValueError()
        except (ValueError,AssertionError): return await message.answer('HH:MM HH:MM (UTC)')
        await db.merge(QuietHours(user_id=uid,start=a,end=b)); await db.commit(); await message.answer(tr(lang,'done'))
    elif action=='search':
        if not 1<=len(value)<=100: return await message.answer('1–100')
        rows=[]; needle=value.casefold()
        stream=await db.stream_scalars(select(MessageLog).where(MessageLog.recipient_id==uid,MessageLog.deleted.is_(False)).order_by(MessageLog.id.desc()).execution_options(yield_per=200))
        try:
            async for row in stream:
                if needle in (row.text or '').casefold() or needle in (row.caption or '').casefold(): rows.append(row)
                if len(rows)>=30: break
        finally: await stream.close()
        await message.answer(l(lang,'search') if rows else tr(lang,'empty'),reply_markup=kb(lang,*[[button(f'#{x.id} {(x.text or x.caption or x.content_type)[:35]}',f'v2:view:{x.id}')] for x in rows]))
    await state.clear()

async def confirmation(message,j,lang):
    notice=tr(lang,'channel_notice') if j.channel_id else txt(lang,'Подтверди отправку получателю.','Confirm delivery to the recipient.','Підтвердь надсилання одержувачу.')
    await message.answer(f'#{j.id} · {j.due_at:%d.%m.%Y %H:%M} UTC\n'+html.escape(json.loads(j.payload)['text'])+'\n\n'+notice,reply_markup=kb(lang,[B(lang,'confirm',f'queue:{j.id}'),B(lang,'cancel',f'canceljob:{j.id}')]))

@router.message(Command('more','draft','schedule','poll'))
async def compose(message,db,state,settings,limiter):
    uid=message.from_user.id; ok,lang=await access(db,uid)
    if not ok: return await message.answer(tr(lang,'restricted'))
    cmd,_,value=message.text.partition(' '); cmd=cmd.split('@')[0][1:]; value=value.strip()
    if cmd=='more': return await home(message,db,lang)
    if not await enabled(db,cmd): return await message.answer(tr(lang,'restricted'))
    if not value:
        if cmd in ('draft','schedule'): return await list_jobs(message,db,uid,lang,cmd)
        return await message.answer('/poll Question | A | B')
    return await create_job(message,db,state,settings,limiter,uid,lang,cmd,value)

async def create_job(message,db,state,settings,limiter,uid,lang,cmd,value):
    if cmd not in ('draft','schedule','poll') or not await enabled(db,cmd): return await message.answer(tr(lang,'restricted'))
    data=await state.get_data(); target=data.get('reply_target') or data.get('anon_target')
    if not target: return await message.answer(tr(lang,'no_target'))
    if not await limiter.allowed(uid): return await message.answer(tr(lang,'rate'))
    due=datetime.utcnow(); kind='text'; payload={'module':cmd}
    try:
        if cmd=='schedule':
            minutes,_,value=value.partition(' '); minutes=int(minutes)
            if not 1<=minutes<=43200: raise ValueError()
            due+=timedelta(minutes=minutes)
        elif cmd=='poll':
            q,choices=parse_poll(value); kind='poll'; payload.update(question=q,choices=choices); value=q+'\n'+'\n'.join(choices)
        if not 1<=len(value)<=1500: raise ValueError()
    except ValueError: return await message.answer('/draft text\n/schedule 60 text\n/poll Question | A | B')
    if not await valid_delivery(db,uid,target,settings,value,data.get('reply_to_log_id')): return await message.answer(tr(lang,'restricted')+' /start')
    n=await db.scalar(select(func.count()).select_from(OutgoingJob).where(OutgoingJob.sender_id==uid,OutgoingJob.status.in_(['draft','confirm','queued','sending'])))
    if n>=10: return await message.answer('Max: 10')
    payload['text']=value; j=OutgoingJob(sender_id=uid,recipient_id=target,reply_log_id=data.get('reply_to_log_id'),kind=kind,payload=json.dumps(payload,ensure_ascii=False),due_at=due,status='draft' if cmd=='draft' else 'confirm',channel_id=await channel_id(db,settings)); db.add(j); await db.commit(); await db.refresh(j); await state.clear()
    if cmd=='draft': return await message.answer(tr(lang,'done'),reply_markup=kb(lang,[B(lang,'send',f'senddraft:{j.id}'),B(lang,'cancel',f'canceljob:{j.id}')]))
    await confirmation(message,j,lang)
