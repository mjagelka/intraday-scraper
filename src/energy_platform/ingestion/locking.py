"""Per-scraper PostgreSQL advisory lock on a dedicated connection."""

import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

logger = logging.getLogger(__name__)


def lock_key(source: str, market: str) -> int:
    """Stable signed 64-bit advisory-lock key derived from source + market."""
    digest = hashlib.sha256(f"{source}:{market}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def create_lock_engine(database_url: str) -> AsyncEngine:
    """Engine whose connections are never pooled.

    Closing the connection ends the session and Postgres releases the lock, so a lock can never
    leak into a pool. Autocommit keeps the session out of an open transaction.
    """
    return create_async_engine(database_url, poolclass=NullPool, isolation_level="AUTOCOMMIT")


@asynccontextmanager
async def try_advisory_lock(engine: AsyncEngine, key: int) -> AsyncIterator[bool]:
    """Try to take the lock without waiting; yields whether it was acquired.

    The connection is held for the whole ``with`` block. It is released on exit, and by Postgres
    automatically if the process dies (the connection drops).
    """
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT pg_try_advisory_lock(CAST(:key AS bigint))"), {"key": key}
        )
        acquired = bool(result.scalar_one())
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    await conn.execute(
                        text("SELECT pg_advisory_unlock(CAST(:key AS bigint))"), {"key": key}
                    )
                except Exception:  # connection lost: Postgres has already released the lock
                    logger.warning("advisory unlock failed", exc_info=True)
