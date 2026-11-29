from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

engine: AsyncEngine | None = None
session_factory: async_sessionmaker[AsyncSession] | None = None


async def init_database() -> None:
    global engine, session_factory

    if engine is None:
        engine = create_async_engine(
            get_settings().database_url,
            pool_pre_ping=True,
            hide_parameters=True,
            pool_size=5,
            max_overflow=10,
        )
        session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )


async def close_database() -> None:
    global engine, session_factory

    if engine is not None:
        await engine.dispose()
    engine = None
    session_factory = None


async def get_db_session() -> AsyncIterator[AsyncSession]:
    await init_database()
    if session_factory is None:
        raise RuntimeError("Database session factory is not initialized")

    async with session_factory() as session:
        yield session


async def check_database() -> bool:
    await init_database()
    if engine is None:
        return False

    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return True
