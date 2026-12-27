"""Which databases `uv run reset-db` may delete."""
import pytest
from dev_tools.database import check_disposable
from dev_tools.reset import database_name


@pytest.mark.parametrize("name", ["nexuscore_dev", "nexuscore_dev_events", "nexuscore_test"])
def test_databases_made_for_development_can_be_reset(name: str):
    check_disposable(name, "localhost")


@pytest.mark.parametrize("name", ["thorny", "postgres", "nexuscore", "nexuscore_developer", "nexuscore_dev_", '"_test'])
def test_other_databases_cannot_be_reset(name: str):
    with pytest.raises(ValueError):
        check_disposable(name, "localhost")


def test_databases_on_another_computer_cannot_be_reset():
    with pytest.raises(ValueError):
        check_disposable("nexuscore_dev", "db.example.com")


def test_a_feature_gets_its_own_database():
    assert database_name(None) == "nexuscore_dev"
    assert database_name("Quest-Events") == "nexuscore_dev_quest_events"
