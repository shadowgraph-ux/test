import asyncio, logging, os, sqlite3, tempfile
from pathlib import Path
from datetime import datetime, timedelta
from sqlalchemy import update
from bot.database.models import MessageLog

async def maintenance_loop(db):
    while True:
        try:
            days=int(os.getenv('TEXT_RETENTION_DAYS','0'))
            if days>0:
                async with db.sessions() as session:
                    await session.execute(update(MessageLog).where(MessageLog.created_at<datetime.utcnow()-timedelta(days=days)).values(text=None,caption=None)); await session.commit()
            url=db.engine.url
            if os.getenv('AUTO_BACKUP','0')=='1' and url.get_backend_name()=='sqlite' and url.database not in (None,':memory:'):
                def snapshot():
                    directory=Path('backups'); directory.mkdir(mode=0o700,exist_ok=True)
                    fd,path=tempfile.mkstemp(prefix='daily-',suffix='.db',dir=directory); os.close(fd)
                    with sqlite3.connect(url.database) as source, sqlite3.connect(path) as dest: source.backup(dest)
                await asyncio.to_thread(snapshot)
        except Exception:
            logging.exception('Maintenance failed')
        await asyncio.sleep(86400)
