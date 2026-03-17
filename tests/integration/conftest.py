"""Shared fixtures for integration tests using testcontainers."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator, Generator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

from mail_common.database import create_engine, create_session_factory
from mail_common.models.base import Base


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create a single event loop for the entire test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def postgres_container() -> Generator[PostgresContainer, None, None]:
    """Start a PostgreSQL container for the test session."""
    with PostgresContainer("postgres:16-alpine") as pg:
        yield pg


@pytest.fixture(scope="session")
def redis_container() -> Generator[RedisContainer, None, None]:
    """Start a Redis container for the test session."""
    with RedisContainer("redis:7-alpine") as redis:
        yield redis


@pytest.fixture(scope="session")
def database_url(postgres_container: PostgresContainer) -> str:
    """Return the async database URL for the test PostgreSQL instance."""
    url = postgres_container.get_connection_url()
    # Convert psycopg2 URL to asyncpg URL
    return url.replace("psycopg2", "asyncpg", 1)


@pytest.fixture(scope="session")
def redis_url(redis_container: RedisContainer) -> str:
    """Return the Redis URL for the test Redis instance."""
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    return f"redis://{host}:{port}/0"


@pytest_asyncio.fixture(scope="session")
async def engine(database_url: str):
    """Create a SQLAlchemy async engine and initialize all tables."""
    eng = create_engine(database_url)

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield eng

    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await eng.dispose()


@pytest_asyncio.fixture
async def session(engine) -> AsyncGenerator[AsyncSession, None]:
    """Provide a transactional DB session that rolls back after each test."""
    session_factory = create_session_factory(engine)

    async with session_factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def seed_domain(session: AsyncSession):
    """Seed a test domain and return it."""
    from mail_common.models.domain import Domain

    domain = Domain(
        id=uuid.uuid4(),
        name="test.example.com",
        is_active=True,
    )
    session.add(domain)
    await session.flush()
    return domain


@pytest_asyncio.fixture
async def seed_user(session: AsyncSession, seed_domain):
    """Seed a test user with a personal mailbox and return (user, mailbox)."""
    from argon2 import PasswordHasher

    from mail_common.models.mailbox import Mailbox, MailboxType
    from mail_common.models.message import ImapFolder
    from mail_common.models.user import User

    ph = PasswordHasher()
    user = User(
        id=uuid.uuid4(),
        username="testuser",
        primary_email=f"testuser@{seed_domain.name}",
        password_hash=ph.hash("testpassword123"),
        preferred_language="en",
    )
    session.add(user)
    await session.flush()

    mailbox = Mailbox(
        id=uuid.uuid4(),
        address=user.primary_email,
        domain_id=seed_domain.id,
        owner_id=user.id,
        type=MailboxType.PERSONAL,
    )
    session.add(mailbox)
    await session.flush()

    for folder_name in ("INBOX", "Sent", "Drafts", "Trash", "Junk"):
        session.add(ImapFolder(mailbox_id=mailbox.id, name=folder_name))
    await session.flush()

    return user, mailbox
