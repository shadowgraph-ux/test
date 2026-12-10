from sqlalchemy import select
from bot.database.models import Preferences, UserBlock, InboxState, BotOption

async def preferences(db, uid):
    row = await db.get(Preferences, uid)
    if row is None:
        row = Preferences(user_id=uid)
        db.add(row)
        await db.commit()
    return row

async def inbox_state(db, uid, lid):
    row = await db.get(InboxState, (uid, lid))
    if row is None:
        row = InboxState(user_id=uid, log_id=lid)
        db.add(row)
        await db.commit()
    return row

async def option(db, key, default):
    row = await db.get(BotOption, key)
    return row.value if row else default

async def blocked(db, recipient, sender):
    return await db.get(UserBlock, (recipient, sender)) is not None

async def alias_id(db, alias):
    return await db.scalar(select(Preferences.user_id).where(Preferences.alias == alias.lower()))
