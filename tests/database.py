import asyncpg
from alembic.util import CommandError
from dev_tools.database import create_if_missing, migrate

from src.settings import settings


def prepare_database() -> None:
    """Creates the test database if it doesn't exist yet, and runs the migrations it's missing."""
    try:
        create_if_missing(settings.DATABASE_NAME)
    except (OSError, asyncpg.PostgresError) as error:
        raise RuntimeError(
            f"Can't connect to Postgres at {settings.DATABASE_HOST}:{settings.DATABASE_PORT} for the test database. "
            f"Is it running, and are the settings in tests.env right? ({error})"
        ) from error

    try:
        migrate()
    except CommandError as error:
        raise RuntimeError(
            f"Can't migrate '{settings.DATABASE_NAME}'. If another branch migrated it, drop it and run the tests "
            f"again to get a new one. ({error})"
        ) from error
