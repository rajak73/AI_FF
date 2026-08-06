import os

import fakeredis.aioredis
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.db.base import Base
from app.models import *

# Models use Postgres-specific types (UUID, JSONB, native ENUM), so tests run
# against a real Postgres database rather than SQLite. Point this at the
# docker-compose `postgres` service on its host-mapped port (see README —
# 5433, to avoid clashing with any local Postgres on 5432), a separate
# `skillmatch_test` database so tests never touch dev data.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://skillmatch:skillmatch@localhost:5433/skillmatch_test",
)


@pytest.fixture
async def db_engine():
    engine = create_async_engine(TEST_DATABASE_URL, future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def db_session(db_engine):
    session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session


@pytest.fixture
def redis_client():
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


@pytest.fixture
def settings():
    return Settings(
        jwt_secret="test-secret",
        otp_max_per_number_per_hour=5,
        otp_max_per_ip_per_minute=3,
        otp_ttl_seconds=300,
        otp_length=6,
    )
