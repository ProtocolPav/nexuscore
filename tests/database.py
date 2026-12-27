import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

import asyncpg
from dev_tools.database import connect, create_if_missing, delete, migrate

from src.settings import settings


@contextmanager
def new_database() -> Iterator[None]:
    """
    Creates the test database again with all migrations, and deletes it afterwards.

    A second test run on the same database waits until this one is done, so it can't delete it halfway.
    """
    name = settings.DATABASE_NAME
    with asyncio.Runner() as runner:
        try:
            lock = runner.run(connect("postgres"))
        except (OSError, asyncpg.PostgresError) as error:
            raise RuntimeError(
                f"Can't connect to Postgres at {settings.DATABASE_HOST}:{settings.DATABASE_PORT} for the test "
                f"database. Is it running, and are the settings in tests.env right? ({error})"
            ) from error
        try:
            # Postgres releases it by itself when a run is stopped
            runner.run(lock.execute("SELECT pg_advisory_lock(hashtext($1))", name))
            try:
                # A run that was stopped can have left one behind
                delete(name)
                create_if_missing(name)
                migrate()
                yield
            finally:
                delete(name)
        finally:
            runner.run(lock.close())
