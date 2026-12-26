import asyncio
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config
from alembic.util import CommandError

from src.settings import settings

ALEMBIC_INI = Path(__file__).parent.parent / "alembic.ini"


async def _create_if_missing() -> None:
    # A database can't be created from inside itself, and every server has this one
    connection = await asyncpg.connect(
        database="postgres",
        user=settings.DATABASE_USER,
        password=settings.DATABASE_PASSWORD,
        host=settings.DATABASE_HOST,
        port=settings.DATABASE_PORT,
        timeout=5,
    )
    try:
        name = settings.DATABASE_NAME
        if not await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            quoted = name.replace('"', '""')
            await connection.execute(f'CREATE DATABASE "{quoted}"')
    finally:
        await connection.close()


def prepare_database() -> None:
    """Creates the test database if it doesn't exist yet, and runs the migrations it's missing."""
    try:
        asyncio.run(_create_if_missing())
    except (OSError, asyncpg.PostgresError) as error:
        raise RuntimeError(
            f"Can't connect to Postgres at {settings.DATABASE_HOST}:{settings.DATABASE_PORT} for the test database. "
            f"Is it running, and are the settings in tests.env right? ({error})"
        ) from error

    try:
        command.upgrade(Config(str(ALEMBIC_INI)), "head")
    except CommandError as error:
        raise RuntimeError(
            f"Can't migrate '{settings.DATABASE_NAME}'. If another branch migrated it, drop it and run the tests "
            f"again to get a new one. ({error})"
        ) from error
