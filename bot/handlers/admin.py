import asyncio, html, os, sqlite3, tempfile
from datetime import datetime, timedelta
from pathlib import Path
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile
from sqlalchemy import select, func, text
from bot.database.models import User, MessageLog, Report, AdminRole, BotOption
from bot.services.repository import recent_logs, recent_actions, set_ban, stats, log_action
from bot.services.features import option
from bot.services.v4_rules import allowed_role
from bot.keyboards.common import button, markup
router=Router()
router.message.filter(F.chat.type=='private')
router.callback_query.filter(F.message.chat.type=='private')
class AdminState(StatesGroup):
    input=State()

async def role(db, uid, settings):
    if settings.admin_id and uid==settings.admin_id: return 'owner'
    row=await db.get(AdminRole,uid)
    user=await db.get(User,uid)
    return row.role if row and user and user.consented and not user.is_banned and row.role in ('moderator','analyst','support') else None

def menu(r):
    rows=[]
    for pair in [[('👥 Пользователи','users'),('🔍 Поиск','search')],[('📊 Аналитика','stats'),('⚠️ Жалобы','reports')],[('🚫 Блокировки','bans'),('🟢 Статус','status')],[('📢 Рассылка','broadcast'),('📋 Журнал','logs')],[('💾 Резервная копия','backup'),('⚙️ Настройки','settings')],[('👮 Администраторы','roles'),('📨 Сообщения','messages')]]:
        row=[button(label,'ap:'+action) for label,action in pair if allowed_role(r,action)]
        if row: rows.append(row)
    if r in ('owner','moderator','analyst'): rows.append([button('📈 Графики','a4:graph'),button('🖥 Мониторинг','a4:monitor')])
    if r=='owner': rows.extend([[button('📡 Каналы','a4:channels'),button('🎨 Редактор','a4:editor')],[button('🧩 Модули','a4:modules'),button('🔑 Роли 4.0','a4:roles')],[button('⚠️ Оповещения','a4:alerts')]])
    return markup(*rows)
def back(): return markup([button('⬅️ Админка','ap:home')])
async def count(db, model, *where): return await db.scalar(select(func.count()).select_from(model).where(*where)) or 0
async def overview(db):
    now=datetime.utcnow(); day=now.replace(hour=0,minute=0,second=0,microsecond=0)
    u,m=await stats(db)
    return f'👑 <b>УС | ADMIN CENTER 4.0</b>\n\n👥 Пользователи: {u}\n🆕 Новые сегодня: {await count(db,User,User.created_at>=day)}\n📨 Сообщения: {m}\n🚫 Заблокированы: {await count(db,User,User.is_banned.is_(True))}\n⚠️ Жалобы: {await count(db,Report,Report.status=="open")}\n\nСоздатель — УС'

@router.message(Command('admin'))
async def admin(message,db,settings,state):
    r=await role(db,message.from_user.id,settings)
    if not r: return await message.answer('Admin only.')
    await state.clear(); await log_action(db,message.from_user.id,'open_admin'); await message.answer(await overview(db) if r!='support' else 'УС | ADMIN CENTER 4.0 · support',reply_markup=menu(r))

async def user_view(message,db,uid,settings):
    u=await db.get(User,uid)
    if not u: return await message.answer('Пользователь не найден.',reply_markup=back())
    return await message.answer(f'<b>ID {u.id}</b>\n@{html.escape(u.username or "-")}\nБлокировка: {u.is_banned}\nСогласие: {u.consented}',reply_markup=markup([button('🚫 Ban',f'ap:ban:{uid}'),button('✅ Unban',f'ap:unban:{uid}')],[button('⬅️ Назад','ap:home')]))

async def show(message,db,settings,state,actor,r,action,arg=None):
    if not allowed_role(r,action): return await message.answer('Недостаточно прав.',reply_markup=back())
    owner=r=='owner'; await log_action(db,actor,'panel_'+action)
    if action=='home':
        await state.clear(); return await message.answer(await overview(db) if r!='support' else 'УС | ADMIN CENTER 4.0 · support',reply_markup=menu(r))
    if action in ('users','bans'):
        page=int(arg or 0); q=select(User)
        if action=='bans': q=q.where(User.is_banned.is_(True))
        rows=(await db.scalars(q.order_by(User.id).offset(page*12).limit(13))).all()
        keys=[[button(f'{u.id} '+('🚫' if u.is_banned else '')+f' @{u.username or "-"}',f'ap:user:{u.id}')] for u in rows[:12]]
        nav=[]
        if page: nav.append(button('◀',f'ap:{action}:{page-1}'))
        if len(rows)>12: nav.append(button('▶',f'ap:{action}:{page+1}'))
        if nav: keys.append(nav)
        return await message.answer('👥 Пользователи' if rows else 'Нет записей',reply_markup=markup(*keys,[button('⬅️ Назад','ap:home')]))
    if action=='user' and arg: return await user_view(message,db,int(arg),settings)
    if action in ('ban','unban') and arg:
        uid=int(arg); u=await db.get(User,uid)
        if not u or await role(db,uid,settings): return await message.answer('Действие недоступно.',reply_markup=back())
        await set_ban(db,uid,action=='ban'); await log_action(db,actor,action,uid); return await user_view(message,db,uid,settings)
    if action=='stats':
        today=datetime.utcnow().replace(hour=0,minute=0,second=0,microsecond=0); lines=[]
        for i in range(6,-1,-1):
            d=today-timedelta(days=i); n=await count(db,MessageLog,MessageLog.created_at>=d,MessageLog.created_at<d+timedelta(days=1)); lines.append((d.strftime('%d.%m'), n))
        types=(await db.execute(select(MessageLog.content_type,func.count()).group_by(MessageLog.content_type))).all()
        return await message.answer(await overview(db)+'\n\n<b>Сообщения за 7 дней (UTC)</b>\n'+'\n'.join(f'{d} | {n} '+('▰'*round(12*n/max(1,max(v for _,v in lines)))) for d,n in lines)+'\n\n<b>Типы</b>\n'+'\n'.join(f'{html.escape(t)}: {n}' for t,n in types),reply_markup=back())
    if action=='reports':
        rows=(await db.scalars(select(Report).where(Report.status=='open').order_by(Report.id.desc()).limit(20))).all()
        return await message.answer('⚠️ Открытые жалобы' if rows else 'Нет открытых жалоб',reply_markup=markup(*[[button(f'#{x.id} · сообщение #{x.log_id}',f'ap:report:{x.id}')] for x in rows],[button('⬅️ Назад','ap:home')]))
    if action=='report' and arg:
        report=await db.get(Report,int(arg)); log=await db.get(MessageLog,report.log_id) if report else None
        if not report or not log: return await message.answer('Запись недоступна.',reply_markup=back())
        body=html.escape((log.text or log.caption or log.content_type)[:2000]); actions=[]
        if allowed_role(r,'ban'): actions.append([button('🚫 Заблокировать автора',f'ap:ban:{log.sender_id}'),button('✅ Закрыть',f'ap:close:{report.id}')])
        return await message.answer(f'Жалоба #{report.id}\nСтатус: {report.status}\nСообщение #{log.id}\n{body}',reply_markup=markup(*actions,[button('⬅️ Назад','ap:reports')]))
    if action=='close' and arg:
        report=await db.get(Report,int(arg))
        if report: report.status='closed'; await db.commit()
        return await message.answer('Закрыто.',reply_markup=back())
    if action=='status':
        await db.execute(text('SELECT 1')); return await message.answer('🟢 Бот отвечает\n🟢 База доступна\nРежим обслуживания: '+await option(db,'maintenance','0')+'\nUTC: '+str(datetime.utcnow()),reply_markup=back())
    if not owner and action!='search': return await message.answer('Недостаточно прав.',reply_markup=back())
    if action in ('search','broadcast','addrole','removerole','words'):
        await state.set_state(AdminState.input); await state.set_data({'admin_action':action}); prompt={'search':'Введите ID пользователя.','broadcast':'Введите текст рассылки. Затем подтвердите.','addrole':'Введите ID нового модератора.','removerole':'Введите ID модератора для удаления.','words':'Введите слова через запятую (или - для отключения).'}[action]
        return await message.answer(prompt,reply_markup=back())
    if action=='send':
        data=await state.get_data(); payload=data.get('broadcast_text'); await state.clear()
        if not payload: return await message.answer('Нет ожидающей рассылки.',reply_markup=back())
        sent=failed=0; last=0
        while True:
            ids=(await db.scalars(select(User.id).where(User.id>last,User.consented.is_(True),User.is_banned.is_(False)).order_by(User.id).limit(100))).all()
            if not ids: break
            for uid in ids:
                try: await message.bot.send_message(uid,payload,parse_mode=None); sent+=1
                except Exception: failed+=1
                await asyncio.sleep(.05)
            last=ids[-1]
        await log_action(db,actor,'broadcast',details=f'sent={sent}, failed={failed}'); return await message.answer(f'Отправлено: {sent}. Ошибок: {failed}.',reply_markup=back())
    if action=='logs':
        rows=await recent_actions(db,25); return await message.answer(html.escape('\n'.join(f'{x.created_at:%d.%m %H:%M} {x.admin_id} {x.action}' for x in rows) or 'Нет записей'),reply_markup=back())
    if action=='messages':
        rows=await recent_logs(db,25); return await message.answer(html.escape('\n'.join(f'#{x.id} {x.content_type} {x.created_at:%d.%m %H:%M}' for x in rows) or 'Нет записей'),reply_markup=back())
    if action=='roles':
        rows=(await db.scalars(select(AdminRole))).all(); return await message.answer('Владелец: '+str(settings.admin_id)+'\nМодераторы: '+', '.join(str(x.user_id) for x in rows),reply_markup=markup([button('➕ Добавить','ap:addrole'),button('➖ Удалить','ap:removerole')],[button('⬅️ Назад','ap:home')]))
    if action=='settings':
        return await message.answer('⚙️ Настройки\nОбслуживание: '+await option(db,'maintenance','0')+'\nCAPTCHA: '+await option(db,'captcha','0')+'\nФильтр: '+html.escape(await option(db,'blocked_words','-')),reply_markup=markup([button('🔧 Переключить обслуживание','ap:maintenance')],[button('🛡 Настроить фильтр','ap:words'),button('🤖 CAPTCHA','ap:captcha')],[button('⬅️ Назад','ap:home')]))
    if action in ('maintenance','captcha'):
        value='0' if await option(db,action,'0')=='1' else '1'; await db.merge(BotOption(key=action,value=value)); await db.commit(); return await message.answer(action+': '+value,reply_markup=back())
    if action=='backup':
        # Server-local snapshot only, not sent into Telegram or exposed to other admins.
        url=db.bind.url
        if url.get_backend_name()!='sqlite' or not url.database or url.database==':memory:': return await message.answer('Для PostgreSQL используйте pg_dump на сервере.',reply_markup=back())
        directory=Path('backups'); directory.mkdir(mode=0o700,exist_ok=True)
        def snapshot():
            fd,path=tempfile.mkstemp(prefix='backup-',suffix='.db',dir=directory); os.close(fd)
            with sqlite3.connect(url.database) as source, sqlite3.connect(path) as dest: source.backup(dest)
            return Path(path).name
        name=await asyncio.to_thread(snapshot); return await message.answer('Локальная резервная копия: '+html.escape(name),reply_markup=back())
    return await message.answer('Неизвестное действие.',reply_markup=back())

@router.callback_query(F.data.startswith('ap:'))
async def panel(call,db,settings,state):
    actor=call.from_user.id; r=await role(db,actor,settings)
    if not r: return await call.answer('Not allowed',show_alert=True)
    parts=call.data.split(':'); action=parts[1]; arg=parts[2] if len(parts)==3 and parts[2].isdigit() and 0<=int(parts[2])<2**63 else None
    await call.answer(); await show(call.message,db,settings,state,actor,r,action,arg)

@router.callback_query(F.data.startswith('adminban:')|F.data.startswith('adminunban:'))
async def legacy_ban(call,db,settings,state):
    if await role(db,call.from_user.id,settings)!='owner': return await call.answer('Not allowed',show_alert=True)
    action,uid=call.data.split(':',1)
    if not uid.isdigit(): return await call.answer('Invalid',show_alert=True)
    await call.answer(); await show(call.message,db,settings,state,call.from_user.id,'owner','ban' if action=='adminban' else 'unban',uid)

@router.message(Command('stats','users','messages','logs','search','ban','unban','broadcast'))
async def legacy_commands(message,db,settings,state):
    actor=message.from_user.id; r=await role(db,actor,settings)
    if not r: return await message.answer('Admin only.')
    cmd,_,arg=(message.text or '').partition(' '); cmd=cmd.split('@')[0][1:]
    if cmd=='broadcast' and r=='owner' and arg:
        if len(arg)>3500: return await message.answer('Не более 3500 символов.')
        await state.set_state(AdminState.input); await state.set_data({'broadcast_text':arg}); return await message.answer('Подтвердите рассылку:\n'+html.escape(arg),reply_markup=markup([button('✅ Отправить','ap:send')],[button('❌ Отмена','ap:home')]))
    if cmd in ('search','ban','unban') and arg.isdigit(): return await show(message,db,settings,state,actor,r,'user' if cmd=='search' else cmd,arg)
    if cmd in ('ban','unban'): return await message.answer('Укажите ID.',reply_markup=back())
    await show(message,db,settings,state,actor,r,cmd)

@router.message(AdminState.input,F.text,~F.text.startswith("/"))
async def admin_input(message,db,settings,state):
    actor=message.from_user.id; r=await role(db,actor,settings); data=await state.get_data(); action=data.get('admin_action'); value=message.text.strip()
    if not r: return await state.clear()
    if action=='search' and allowed_role(r,'search'):
        if not value.isdigit() or not 0<int(value)<2**63: return await message.answer('Введите числовой ID.')
        await state.clear(); return await user_view(message,db,int(value),settings)
    if r!='owner': return await state.clear()
    if action=='broadcast':
        if len(value)>3500: return await message.answer('Не более 3500 символов.')
        await state.set_data({'broadcast_text':value}); return await message.answer('Подтвердите:\n'+html.escape(value),reply_markup=markup([button('✅ Отправить','ap:send')],[button('❌ Отмена','ap:home')]))
    if action in ('addrole','removerole'):
        if not value.isdigit() or not 0<int(value)<2**63: return await message.answer('Введите числовой ID.')
        uid=int(value)
        if action=='addrole' and uid!=settings.admin_id and (candidate:=await db.get(User,uid)) and not candidate.is_banned and candidate.consented: await db.merge(AdminRole(user_id=uid,role='moderator'))
        elif action=='removerole':
            row=await db.get(AdminRole,uid)
            if row: await db.delete(row)
        else: return await message.answer('Пользователь должен сначала запустить бота.')
    elif action=='words':
        if len(value)>255: return await message.answer('Максимум 255 символов.')
        await db.merge(BotOption(key='blocked_words',value='' if value=='-' else value))
    else: return await message.answer('Нет активного действия.',reply_markup=back())
    await db.commit(); await log_action(db,actor,action); await state.clear(); await message.answer('✅ Готово',reply_markup=back())
