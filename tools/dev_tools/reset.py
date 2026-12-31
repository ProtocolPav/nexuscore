"""`uv run reset-db`: a new development database, migrated and filled with the fixtures."""
import argparse
import asyncio
import os
import re
import sys
import time
from datetime import datetime, timezone

import asyncpg
from alembic.util import CommandError
from dotenv import load_dotenv

from dev_tools import database

# Settings are read on import and must all have a value, but only the database ones are used here
UNUSED_SETTINGS = ("JWT_SECRET", "WEBHOOK_URL", "R2_ACCESS_KEY", "R2_SECRET_KEY", "R2_ACCOUNT_ID", "R2_BUCKET_NAME")


def database_name(suffix: str | None) -> str:
    if not suffix:
        return database.DEV_DATABASE
    return f"{database.DEV_DATABASE}_{re.sub(r'[^a-z0-9]+', '_', suffix.lower()).strip('_')}"


async def _load_fixtures(name: str) -> None:
    from dev_tools.fixtures import load

    connection = await database.connect(name)
    try:
        async with connection.transaction():
            await load(connection, datetime.now(timezone.utc))
    finally:
        await connection.close()


def build(name: str) -> None:
    """Deletes the database if it exists, and creates it again with the migrations and fixtures."""
    from src.settings import settings

    database.delete(name)
    database.create_if_missing(name)
    # The migrations run on the database in the settings
    settings.DATABASE_NAME = name
    database.migrate()
    asyncio.run(_load_fixtures(name))


def _use_settings(name: str) -> None:
    # The same file as the tests, for the user, password, host and port
    load_dotenv(database.PROJECT / "tests.env", override=False)
    os.environ["DATABASE_NAME"] = name
    os.environ.setdefault("DATABASE_HOST", "localhost")
    for setting in UNUSED_SETTINGS:
        os.environ.setdefault(setting, "unused")

    missing = [setting for setting in ("DATABASE_USER", "DATABASE_PASSWORD") if setting not in os.environ]
    if missing:
        sys.exit(f"{' and '.join(missing)} not set. Copy tests.env.example to tests.env and fill in the password.")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="uv run reset-db",
        description=f"Deletes {database.DEV_DATABASE}, and creates it again with the migrations and test data.",
    )
    parser.add_argument(
        "feature", nargs="?",
        help=f"use a separate database for a feature, e.g. `events` for {database.DEV_DATABASE}_events",
    )
    parser.add_argument("--delete", action="store_true", help="only delete the database")
    arguments = parser.parse_args()

    name = database_name(arguments.feature)
    _use_settings(name)
    started = time.monotonic()
    try:
        if arguments.delete:
            database.delete(name)
            print(f"Deleted {name}.")
            return
        build(name)
    except (OSError, ValueError, CommandError, asyncpg.PostgresError) as error:
        sys.exit(f"Can't {'delete' if arguments.delete else 'reset'} {name}: {error}")

    print(f"{name} is ready ({time.monotonic() - started:.1f}s). Set DATABASE_NAME={name} to use it.")
