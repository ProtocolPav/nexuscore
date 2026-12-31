"""Every test in this folder uses the database."""
from collections.abc import Iterator

import pytest

from tests.helpers.api import Api, Guild, running_api


@pytest.fixture(scope="session", autouse=True)
def database(test_database: None) -> None:
    """Without one, everything in this folder is skipped."""


@pytest.fixture(scope="module")
def api(database: None) -> Iterator[Api]:
    with running_api() as running:
        yield running


@pytest.fixture
def guild(api: Api) -> Guild:
    """A new guild with one user, for this test only."""
    return api.new_guild()


@pytest.fixture
def other_guild(api: Api) -> Guild:
    return api.new_guild()
