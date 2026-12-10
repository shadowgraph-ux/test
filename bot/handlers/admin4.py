import html, io, os, shutil, time
from datetime import datetime, timedelta
from aiogram import Router,F
from aiogram.fsm.state import State,StatesGroup
from aiogram.types import BufferedInputFile
from sqlalchemy import select,func,text
from bot.database.models import User,MessageLog,AdminRole,BotOption,OutgoingJob
from bot.handlers.admin import role,back
from bot.services.repository import log_action
from bot.services.features import option
from bot.services.v4 import channel_id,channel_safe,enabled
from bot.services.v4_rules import MODULES
from bot.keyboards.common import button,markup
router=Router(); router.callback_query.filter(F.message.chat.type=='private'); router.message.filter(F.chat.type=='private')
START=time.monotonic()
class Admin4Input(StatesGroup): value=State()
def k(*rows): return markup(*rows,[button('⬅️ Админка','ap:home')])
def b(label,action): return button(label,'a4:'+action)
async def put(db,key,value): await db.merge(BotOption(key=key,value=str(value))); await db.commit()
async def graph(db):
    from PIL import Image,ImageDraw
    today=datetime.utcnow().replace(hour=0,minute=0,second=0,microsecond=0); rows=[]
    for i in range(13,-1,-1):
        d=today-timedelta(days=i); end=d+timedelta(days=1)
        n=await db.scalar(select(func.count()).select_from(MessageLog).where(MessageLog.created_at>=d,MessageLog.created_at<end))
        u=await db.scalar(select(func.count()).select_from(User).where(User.created_at>=d,User.created_at<end)); rows.append((d.strftime('%d.%m'),n or 0,u or 0))
    im=Image.new('RGB',(960,440),'#17212b'); draw=ImageDraw.Draw(im); draw.text((40,24),'US 4.0 | Activity (UTC) | 14 days',fill='white'); draw.text((40,48),'Blue: messages   Green: new users',fill='#aabccc')
    maximum=max(1,max(max(n,u) for _,n,u in rows)); base=365
    for i in range(5):
        y=base-i*65; draw.line((55,y,930,y),fill='#344557'); draw.text((5,y-7),str(round(maximum*i/4)),fill='#bac7d5')
    for i,(label,n,u) in enumerate(rows):
        x=68+i*62
        for off,val,color in [(0,n,'#69b7ef'),(22,u,'#55cc99')]:
            h=round(val/maximum*260)
            if h: draw.rectangle((x+off,base-h,x+off+18,base-1),fill=color)
        draw.text((x,base+12),label,fill='white')
    buf=io.BytesIO(); im.save(buf,format='PNG'); return buf.getvalue(),rows

@router.callback_query(F.data.startswith('a4:'))
async def panel(call,db,state,settings,bot):
    actor=call.from_user.id; r=await role(db,actor,settings); parts=call.data.split(':'); action=parts[1]; arg=parts[2] if len(parts)==3 else ''
    if not r or (r!='owner' and not (r in ('analyst','moderator') and action in ('monitor','graph'))): return await call.answer('Недостаточно прав',show_alert=True)
    await call.answer(); m=call.message; await log_action(db,actor,'v4_'+action[:40])
    if action=='channels':
        cid=await channel_id(db,settings)
        return await m.answer(f'📡 Канал модерации: {cid or "отключён"}\nПубличный или закрытый канал без привязанной группы обсуждений. Бот должен быть администратором с правом публикации. Копии только после согласия.',reply_markup=k([b('🔄 Изменить','setchannel'),b('🚫 Отключить','offchannel')],[b('📨 Тест','testchannel')]))
    if action=='offchannel': await put(db,'moderation_channel_id',0); return await m.answer('Копирование отключено.',reply_markup=k())
    if action=='testchannel':
        cid=await channel_id(db,settings)
        try:
            if not cid or not await channel_safe(bot,cid): raise ValueError()
            await bot.send_message(cid,'✅ УС 4.0 — тест канала (без пользовательских данных)',protect_content=True)
            return await m.answer('✅ Тест доставлен.',reply_markup=k())
        except Exception: return await m.answer('❌ Канал недоступен или не соответствует условиям.',reply_markup=k())
    if action=='monitor':
        await db.execute(text('SELECT 1')); disk=shutil.disk_usage('.')
        uptime=int(time.monotonic()-START); mem='н/д'; load='н/д'
        try:
            import psutil
            p=psutil.Process(); mem=f'{p.memory_info().rss/1024**2:.1f} MB'; load=f'{psutil.cpu_percent(interval=None):.1f}%'
        except ImportError:
            try:
                import resource
                mem=f'{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MB (peak Linux)'; load=str(os.getloadavg()[0])+' (load 1m)'
            except (ImportError,AttributeError,OSError): pass
        pending=await db.scalar(select(func.count()).select_from(OutgoingJob).where(OutgoingJob.status=='queued'))
        return await m.answer(f'🟢 База доступна\nВремя работы: {uptime//3600}ч {uptime//60%60}м\nCPU: {load}\nRAM процесса: {mem}\nСвободно на диске: {disk.free/1024**3:.2f} GB\nОчередь: {pending}',reply_markup=k())
    if action=='graph':
        png,rows=await graph(db); return await m.answer_photo(BufferedInputFile(png,filename='activity.png'),caption=f'📊 14 дней (UTC)\nСообщения: {sum(x[1] for x in rows)}\nНовые пользователи: {sum(x[2] for x in rows)}',reply_markup=k())
    if action=='modules':
        rows=[]
        for name in MODULES: rows.append([b(('🟢 ' if await enabled(db,name) else '🔴 ')+name,'toggle:'+name)])
        return await m.answer('🧩 Модули 4.0\nОтключение блокирует создание и выполнение новых заданий.',reply_markup=k(*rows))
    if action=='toggle' and arg in MODULES:
        await put(db,'module_'+arg,'0' if await enabled(db,arg) else '1'); return await m.answer(arg+': '+('ON' if await enabled(db,arg) else 'OFF'),reply_markup=k([b('🧩 Модули','modules')]))
    if action=='editor':
        return await m.answer('🎨 Редактор приветствия главного меню. Текст добавляется к стандартному меню; системные предупреждения нельзя изменить.',reply_markup=k([b('🇷🇺 Русский','edit:ru'),b('🇬🇧 English','edit:en'),b('🇺🇦 Українська','edit:uk')]))
    if action=='alerts':
        value=await option(db,'error_alerts','1'); return await m.answer('⚠️ Оповещения владельцу: '+('ON' if value=='1' else 'OFF')+'\nБез текстов сообщений, токенов и ID пользователей. Лимит: раз в 5 минут на тип ошибки.',reply_markup=k([b('🔄 Переключить','alerttoggle'),b('📨 Тест','alerttest')]))
    if action=='alerttoggle': await put(db,'error_alerts','0' if await option(db,'error_alerts','1')=='1' else '1'); return await m.answer('✅',reply_markup=k([b('⚠️ Оповещения','alerts')]))
    if action=='alerttest': return await m.answer('✅ Тест уведомления об ошибке — без данных пользователей.',reply_markup=k())
    if action=='roles':
        rows=(await db.scalars(select(AdminRole).order_by(AdminRole.user_id).limit(50))).all()
        return await m.answer('🔑 Роли\nowner: все права\nmoderator: пользователи, жалобы, блокировки\nanalyst: агрегированная аналитика и статус\nsupport: жалобы (чтение)\n'+html.escape('\n'.join(f'{x.user_id}: {x.role}' for x in rows)),reply_markup=k([b('➕ Назначить роль','setrole'),b('➖ Удалить роль','delrole')]))
    if action in ('setchannel','setrole','delrole') or (action=='edit' and arg in ('ru','en','uk')):
        await state.clear(); await state.set_state(Admin4Input.value); await state.set_data({'a4_action':action,'arg':arg})
        return await m.answer({'setchannel':'Введите ID канала -100… (публичного или закрытого).','setrole':'Введите ID и роль: 12345 analyst / moderator / support','delrole':'Введите ID','edit':'Введите текст (до 240 символов), или - для сброса.'}[action],reply_markup=k())

@router.message(Admin4Input.value,F.text,~F.text.startswith('/'))
async def input_value(message,db,state,settings,bot):
    if await role(db,message.from_user.id,settings)!='owner': return await state.clear()
    data=await state.get_data(); action=data.get('a4_action'); value=message.text.strip()
    if action=='setchannel':
        try:
            cid=int(value)
            if cid>=0 or cid<-(2**63) or not await channel_safe(bot,cid): raise ValueError()
        except Exception: return await message.answer('Канал недоступен, привязана группа обсуждений или у бота нет права публикации. Проверьте ID и права.')
        await put(db,'moderation_channel_id',cid)
    elif action=='edit' and data.get('arg') in ('ru','en','uk'):
        if len(value)>240: return await message.answer('Максимум 240 символов.')
        await put(db,'welcome_'+data['arg'],'' if value=='-' else value)
    elif action in ('setrole','delrole'):
        try:
            parts=value.split(); uid=int(parts[0])
            if not (0<uid<2**63 and uid!=settings.admin_id): raise ValueError()
            if action=='setrole':
                if len(parts)!=2 or parts[1] not in ('moderator','analyst','support'): raise ValueError()
                user=await db.get(User,uid)
                if not user or not user.consented or user.is_banned: raise ValueError()
                await db.merge(AdminRole(user_id=uid,role=parts[1]))
            else:
                row=await db.get(AdminRole,uid)
                if row: await db.delete(row)
            await db.commit()
        except (ValueError,AssertionError,IndexError): return await message.answer('Неверные данные. Пользователь должен запустить бота и согласиться с условиями.')
    else: return await state.clear()
    await log_action(db,message.from_user.id,'v4_'+action); await state.clear(); await message.answer('✅ Сохранено.',reply_markup=k())
