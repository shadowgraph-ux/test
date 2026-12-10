from datetime import datetime, timedelta
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from bot.database.models import AdminActionLog, MessageLog, User

async def upsert_user(db: AsyncSession, tg_user) -> User:
    user = await db.get(User, tg_user.id)
    if not user:
        user = User(id=tg_user.id, username=tg_user.username, first_name=tg_user.first_name, last_name=tg_user.last_name, language_code=tg_user.language_code)
        db.add(user)
    else:
        user.username, user.first_name, user.last_name, user.language_code, user.last_seen = tg_user.username, tg_user.first_name, tg_user.last_name, tg_user.language_code, datetime.utcnow()
    await db.commit(); return user

async def get_user(db, user_id): return await db.get(User, user_id)
async def set_consent(db, user_id, value=True):
    await db.execute(update(User).where(User.id == user_id).values(consented=value)); await db.commit()
async def set_ban(db, user_id, value):
    await db.execute(update(User).where(User.id == user_id).values(is_banned=value)); await db.commit()
async def add_log(db, sender, recipient, message_id, content_type, reply_to=None, **metadata):
    row=MessageLog(sender_id=sender, recipient_id=recipient, telegram_message_id=message_id, content_type=content_type, reply_to_log_id=reply_to, **metadata)
    db.add(row); await db.commit(); await db.refresh(row); return row
async def recent_logs(db, limit=20): return (await db.execute(select(MessageLog).order_by(MessageLog.created_at.desc()).limit(limit))).scalars().all()
async def stats(db):
    users = await db.scalar(select(func.count()).select_from(User))
    messages = await db.scalar(select(func.count()).select_from(MessageLog))
    return users or 0, messages or 0
async def search_logs(db, user_id): return (await db.execute(select(MessageLog).where((MessageLog.sender_id==user_id)|(MessageLog.recipient_id==user_id)).order_by(MessageLog.created_at.desc()).limit(50))).scalars().all()
async def delete_user_data(db, user_id):
    from bot.database.models import LanguagePreference, Preferences, UserBlock, InboxState, Report, HumanVerification, AdminRole
    lids=select(MessageLog.id).where((MessageLog.sender_id==user_id)|(MessageLog.recipient_id==user_id))
    from bot.database.models import SavedMessage, PersonalLink, QuietHours, OutgoingJob
    await db.execute(delete(SavedMessage).where((SavedMessage.user_id==user_id)|SavedMessage.log_id.in_(lids)))
    await db.execute(delete(PersonalLink).where(PersonalLink.user_id==user_id))
    await db.execute(delete(QuietHours).where(QuietHours.user_id==user_id))
    await db.execute(delete(OutgoingJob).where((OutgoingJob.sender_id==user_id)|(OutgoingJob.recipient_id==user_id)))
    await db.execute(delete(InboxState).where((InboxState.user_id==user_id)|InboxState.log_id.in_(lids)))
    await db.execute(delete(Report).where((Report.reporter_id==user_id)|Report.log_id.in_(lids)))
    await db.execute(delete(UserBlock).where((UserBlock.owner_id==user_id)|(UserBlock.blocked_id==user_id)))
    await db.execute(delete(HumanVerification).where(HumanVerification.user_id==user_id))
    await db.execute(delete(AdminRole).where(AdminRole.user_id==user_id))
    await db.execute(delete(Preferences).where(Preferences.user_id==user_id))
    await db.execute(delete(LanguagePreference).where(LanguagePreference.user_id==user_id))
    await db.execute(delete(MessageLog).where((MessageLog.sender_id==user_id)|(MessageLog.recipient_id==user_id)))
    await db.execute(delete(User).where(User.id==user_id)); await db.commit()
async def list_users(db, limit=100): return (await db.execute(select(User).order_by(User.last_seen.desc()).limit(limit))).scalars().all()
async def log_action(db, admin_id, action, target_user_id=None, details=None):
    db.add(AdminActionLog(admin_id=admin_id, action=action, target_user_id=target_user_id, details=details))
    await db.commit()
async def recent_actions(db, limit=50):
    return (await db.execute(select(AdminActionLog).order_by(AdminActionLog.created_at.desc()).limit(limit))).scalars().all()

async def get_language(db, user_id):
    from bot.database.models import LanguagePreference
    row = await db.get(LanguagePreference, user_id)
    return row.code if row else None

async def set_language(db, user_id, code):
    from bot.database.models import LanguagePreference
    await db.merge(LanguagePreference(user_id=user_id, code=code))
    await db.commit()
