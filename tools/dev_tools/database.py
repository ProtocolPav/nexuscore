"""Creates, migrates and deletes the databases used for development and tests."""
import asyncio
import re
import sys
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config

PROJECT = Path(__file__).parents[2]

DEV_DATABASE = "nexuscore_dev"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

# `uv run` commands don't look for `src` in the project folder by themselves
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))


def check_disposable(name: str, host: str) -> None:
    """Raises an error unless this is a local database that is made to be thrown away."""
    if host not in LOCAL_HOSTS:
        raise ValueError(f"Only databases on this computer can be reset, not on '{host}'.")
    if not re.fullmatch(rf"{DEV_DATABASE}(_[a-z0-9_]+)?|[a-z0-9_]+_test", name) or len(name) > 63:
        raise ValueError(
            f"'{name}' can't be reset. Only {DEV_DATABASE}, {DEV_DATABASE}_<name> and names ending in _test can."
        )


async def connect(name: str) -> asyncpg.Connection:
    from src.settings import settings

    return await asyncpg.connect(
        database=name,
        user=settings.DATABASE_USER,
        password=settings.DATABASE_PASSWORD,
        host=settings.DATABASE_HOST,
        port=settings.DATABASE_PORT,
        timeout=5,
    )


async def _create_if_missing(name: str) -> None:
    # A database can't be created from inside itself, and every server has this one
    connection = await connect("postgres")
    try:
        if not await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            quoted = name.replace('"', '""')
            await connection.execute(f'CREATE DATABASE "{quoted}"')
    finally:
        await connection.close()


async def _delete(name: str) -> None:
    from src.settings import settings

    check_disposable(name, settings.DATABASE_HOST)
    connection = await connect("postgres")
    try:
        # FORCE disconnects whoever is still using it, such as a running Nexuscore
        await connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        await connection.close()


def create_if_missing(name: str) -> None:
    asyncio.run(_create_if_missing(name))


def delete(name: str) -> None:
    """Deletes a development or test database. Refuses any other one."""
    asyncio.run(_delete(name))


def migrate() -> None:
    """
    Runs the missing migrations on the database in the settings.

    Uses `heads` because branches that were merged separately can each end in their own migration.
    """
    command.upgrade(Config(str(PROJECT / "alembic.ini")), "heads")
