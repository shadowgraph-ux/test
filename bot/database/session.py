from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from .models import Base
from aiogram import BaseMiddleware

class DatabaseMiddleware(BaseMiddleware):
    def __init__(self, factory):
        self.factory = factory

    async def __call__(self, handler, event, data):
        async with self.factory() as session:
            data["db"] = session
            return await handler(event, data)

class Database:
    def __init__(self, url: str):
        if url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://"):]
        elif url.startswith("postgres://"):
            url = "postgresql+asyncpg://" + url[len("postgres://"):]
        self.engine = create_async_engine(url, future=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False, class_=AsyncSession)
    async def init(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    async def close(self):
        await self.engine.dispose()
