"""Engine, tables, and the single-instance lock."""

import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)

from bot.config import Settings
from bot.models import Base

log = logging.getLogger("puma_bot")

_LOCK_KEY = 7_241_992  # arbitrary application-wide advisory lock number


def make_engine(settings: Settings) -> tuple[AsyncEngine, async_sessionmaker]:
    engine = create_async_engine(settings.async_database_url, pool_pre_ping=True)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def init_db(engine: AsyncEngine) -> None:
    """Create the tables if they are missing (safe to run on every start)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if conn.dialect.name == "postgresql":
            # Older databases have VARCHAR(8): widen it so 87305_брюки fits. Existing rows are kept.
            for table in ("articles", "audit_events"):
                await conn.execute(
                    text(f"ALTER TABLE {table} ALTER COLUMN article_code TYPE VARCHAR(18)")
                )


async def acquire_single_instance(
    engine: AsyncEngine, wait_seconds: int = 120
) -> AsyncConnection | None:
    """Telegram allows ONE long-polling consumer per bot. On PostgreSQL hold an advisory lock for
    the life of the process. While an old copy is still shutting down (a Railway redeploy) wait for
    it instead of fighting it. Returns the connection that must stay open."""
    if engine.dialect.name != "postgresql":
        return None
    conn = await engine.connect()
    for _ in range(wait_seconds // 3):
        got = (
            await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": _LOCK_KEY})
        ).scalar()
        if got:
            return conn
        log.info("Another bot instance holds the lock, waiting")
        await asyncio.sleep(3)
    await conn.close()
    raise SystemExit("Another bot instance is already running. Exiting.")
