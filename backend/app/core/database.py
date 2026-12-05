from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None, *, null_pool: bool = False):
    kwargs: dict = {"pool_pre_ping": True, "connect_args": settings.db_connect_args}
    if null_pool:
        kwargs["poolclass"] = NullPool
    else:
        kwargs.update(pool_size=10, max_overflow=20)
    return create_async_engine(url or settings.async_database_url, **kwargs)


# Serverless functions may be frozen between requests, so they must not keep pooled connections open.
engine = make_engine(null_pool=settings.serverless)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


def worker_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Celery tasks run each job in a fresh event loop, so they need a pool-less engine."""
    return async_sessionmaker(make_engine(null_pool=True), expire_on_commit=False, class_=AsyncSession)
