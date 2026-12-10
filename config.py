from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()

@dataclass(frozen=True)
class Settings:
    bot_token: str
    database_url: str = "sqlite+aiosqlite:///./anonymous_bot.db"
    admin_id: int = 0
    redis_url: str | None = None
    rate_limit_per_minute: int = 10
    moderation_channel_id: int = -1005943478668

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise RuntimeError("BOT_TOKEN is required in .env")
        return cls(token, os.getenv("DATABASE_URL", cls.database_url), int(os.getenv("ADMIN_ID", "0")), os.getenv("REDIS_URL") or None, int(os.getenv("RATE_LIMIT_PER_MINUTE", "10")), int(os.getenv("MODERATION_CHANNEL_ID", "-1005943478668")))
