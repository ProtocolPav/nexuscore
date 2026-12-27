import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from dotenv import load_dotenv

if TYPE_CHECKING:
    from tests.helpers.api import Api, Guild

# Environment variables win over the file
load_dotenv(Path(__file__).parent.parent / "tests.env", override=False)

HAS_DATABASE = "DATABASE_NAME" in os.environ

# As on the server. Some dates, like the start of a month, follow the computer's timezone
os.environ["TZ"] = "UTC"
time.tzset()

# A shorter one gives a warning for every token
os.environ.setdefault("JWT_SECRET", "only-used-by-the-tests-on-this-computer")

# Settings are read on import, so everything must have a value, also without a database
for name in ("DATABASE_NAME", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_HOST",
             "WEBHOOK_URL", "R2_ACCESS_KEY", "R2_SECRET_KEY", "R2_ACCOUNT_ID", "R2_BUCKET_NAME"):
    os.environ.setdefault(name, "test")


def pytest_configure() -> None:
    """The database tests add and delete rows, so they may only run on a database made for them."""
    name = os.environ["DATABASE_NAME"]
    if HAS_DATABASE and not name.endswith("_test"):
        raise pytest.UsageError(
            f"The tests won't use the database '{name}', because its name doesn't end in _test. "
            "Change DATABASE_NAME in tests.env or in your environment variables."
        )


@pytest.fixture(scope="session")
def test_database() -> Iterator[None]:
    """A new, migrated test database for this run. Skips the test when none is set up."""
    if not HAS_DATABASE:
        pytest.skip("No test database set up, copy tests.env.example to tests.env")

    from tests.helpers.database import new_database
    with new_database():
        yield


@pytest.fixture(scope="module")
def api(test_database: None) -> Iterator["Api"]:
    from tests.helpers.api import running_api
    with running_api() as running:
        yield running


@pytest.fixture
def guild(api: "Api") -> "Guild":
    """A new guild with one user, for this test only."""
    return api.new_guild()


@pytest.fixture
def other_guild(api: "Api") -> "Guild":
    return api.new_guild()
