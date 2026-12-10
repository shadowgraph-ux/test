import asyncio, json, logging
from datetime import datetime, timedelta
from sqlalchemy import select, update, func
from bot.database.models import User, OutgoingJob, QuietHours, HumanVerification, MessageLog
from bot.services.features import option, preferences, blocked
from bot.services.repository import add_log, get_language
from bot.services.v4_rules import in_quiet
from bot.keyboards.common import recipient_keyboard
from bot.utils.i18n import tr

async def enabled(db, name):
    return await option(db, 'module_'+name, '1') == '1'

async def channel_id(db, settings):
    return int(await option(db,'moderation_channel_id',str(settings.moderation_channel_id)))

async def channel_safe(bot, cid):
    chat = await bot.get_chat(cid)
    if chat.type != 'channel' or chat.username or getattr(chat,'active_usernames',None) or getattr(chat,'linked_chat_id',None):
        return False
    member = await bot.get_chat_member(cid, (await bot.get_me()).id)
    return member.status == 'creator' or (member.status == 'administrator' and bool(getattr(member,'can_post_messages',False)))

async def silent(db, uid):
    if not (await preferences(db,uid)).notifications: return True
    q = await db.get(QuietHours,uid)
    return bool(q and await enabled(db,'quiet') and in_quiet(q.start,q.end))

async def valid_delivery(db, sender, target, settings, body, reply_id=None):
    a,b=await db.get(User,sender),await db.get(User,target)
    if sender==target or not a or not b or not a.consented or not b.consented or a.is_banned or b.is_banned or await blocked(db,target,sender): return False
    if await option(db,'maintenance','0')=='1' and sender!=settings.admin_id: return False
    if await option(db,'captcha','0')=='1' and not await db.get(HumanVerification,sender): return False
    if any(w.strip().casefold() in body.casefold() for w in (await option(db,'blocked_words','')).split(',') if w.strip()): return False
    if reply_id:
        log=await db.get(MessageLog,reply_id)
        if not log or log.deleted or log.recipient_id!=sender or log.sender_id!=target: return False
    return True

async def notify_error(bot, db, settings, kind):
    if not settings.admin_id or await option(db,'error_alerts','1')!='1': return
    # No exception arguments, content, user IDs, or tokens in alerts.
    from time import monotonic
    now=monotonic(); last=_alerts.get(kind,-1e9)
    if now-last<300: return
    _alerts[kind]=now
    try: await bot.send_message(settings.admin_id,'⚠️ УС 4.0: '+kind+' (подробности в локальном журнале)',parse_mode=None)
    except Exception: pass
_alerts={}

async def run_job(bot, db, settings, job):
    kind=job.kind; payload=json.loads(job.payload); body=payload['text']
    module=payload.get('module','schedule')
    if not await enabled(db,module) or not await valid_delivery(db,job.sender_id,job.recipient_id,settings,body,job.reply_log_id):
        job.status='failed'; job.payload='{}'; await db.commit(); return
    # Consent binds to the original destination. Never redirect a queued copy to a newly configured channel.
    cid=await channel_id(db,settings)
    if cid and cid!=job.channel_id:
        job.status='failed'; job.payload='{}'; await db.commit(); return
    quiet=await silent(db,job.recipient_id)
    if kind=='poll':
        from aiogram.types import InputPollOption
        sent=await bot.send_poll(job.recipient_id,payload['question'],[InputPollOption(text=x,text_parse_mode=None) for x in payload['choices']],is_anonymous=True,disable_notification=quiet,question_parse_mode=None)
    else:
        sent=await bot.send_message(job.recipient_id,body,parse_mode=None,disable_notification=quiet)
    # Persist delivered state before optional notifications; ambiguous failures never auto-retry.
    job.status='sent'; job.payload='{}'; await db.commit()
    log=await add_log(db,job.sender_id,job.recipient_id,sent.message_id,kind,reply_to=job.reply_log_id,text=body)
    if cid and cid==job.channel_id:
        try:
            if await channel_safe(bot,cid):
                await bot.send_message(cid,body,parse_mode=None,protect_content=True)
            else: await notify_error(bot,db,settings,'moderation_destination_invalid')
        except Exception: await notify_error(bot,db,settings,'moderation_copy_failed')
    lang=await get_language(db,job.recipient_id) or 'en'
    try: await bot.send_message(job.recipient_id,tr(lang,'received'),reply_markup=recipient_keyboard(log.id,lang),disable_notification=quiet)
    except Exception: pass
    lang=await get_language(db,job.sender_id) or 'en'
    try: await bot.send_message(job.sender_id,tr(lang,'sent'))
    except Exception: pass

async def jobs_loop(bot, database, settings):
    # Single polling instance only: after restart, never automatically resend a possibly delivered job.
    async with database.sessions() as db:
        await db.execute(update(OutgoingJob).where(OutgoingJob.status=='sending').values(status='uncertain',payload='{}')); await db.commit()
    while True:
        try:
            async with database.sessions() as db:
                ids=(await db.scalars(select(OutgoingJob.id).where(OutgoingJob.status=='queued',OutgoingJob.due_at<=datetime.utcnow()).order_by(OutgoingJob.due_at).limit(25))).all()
            for jid in ids:
                async with database.sessions() as db:
                    result=await db.execute(update(OutgoingJob).where(OutgoingJob.id==jid,OutgoingJob.status=='queued').values(status='sending'))
                    await db.commit()
                    if result.rowcount!=1: continue
                    job=await db.get(OutgoingJob,jid)
                    try: await run_job(bot,db,settings,job)
                    except Exception:
                        logging.exception('Queued delivery failed')
                        await db.rollback(); job=await db.get(OutgoingJob,jid)
                        if job and job.status=='sending': job.status='uncertain'; job.payload='{}'; await db.commit()
                        await notify_error(bot,db,settings,'queued_delivery_failed')
                    await asyncio.sleep(.2)
        except Exception:
            logging.exception('Job worker failed')
            try:
                async with database.sessions() as db: await notify_error(bot,db,settings,'job_worker_failed')
            except Exception: pass
        await asyncio.sleep(5)
