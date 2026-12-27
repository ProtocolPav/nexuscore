"""The pins on the map. They don't belong to a guild yet."""
import pytest

from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import EMPTY_TOTALS_ARE_404
from tests.helpers.projects import new_project

PIN = {"name": "Bakery", "description": "Bread", "coordinates": [1, 64, 2], "dimension": "minecraft:overworld",
       "pin_type": "shop"}


@pytest.fixture
def no_pins(guild: Guild) -> None:
    guild.api.sql("UPDATE projects.project SET pin_id = NULL")
    guild.api.sql("DELETE FROM projects.pins")


@pytest.fixture
def pin(guild: Guild, no_pins: None) -> dict:
    return ok(guild.post("/pins", PIN), 201)


def test_a_new_pin_is_saved_as_sent(guild: Guild, pin: dict):
    assert pin == {"id": pin["id"], **PIN}
    assert ok(guild.get(f"/pins/{pin['id']}")) == pin
    assert ok(guild.get("/pins")) == [pin]


@pytest.mark.parametrize("missing", list(PIN))
def test_a_pin_needs_everything(guild: Guild, missing: str):
    refused(guild.post("/pins", {field: value for field, value in PIN.items() if field != missing}), 422)


@pytest.mark.parametrize("changes", [{"name": "Butcher"}, {"coordinates": [5, 6, 7]}, {"pin_type": "farm"}], ids=str)
def test_an_edit_of_a_pin_only_changes_what_is_sent(guild: Guild, pin: dict, changes: dict):
    assert ok(guild.patch(f"/pins/{pin['id']}", changes)) == {**pin, **changes}
    assert ok(guild.get(f"/pins/{pin['id']}")) == {**pin, **changes}


def test_an_unknown_pin_is_not_found(guild: Guild):
    refused(guild.get("/pins/2000000000"), 404, "pin")
    refused(guild.patch("/pins/2000000000", {"name": "Changed"}), 404, "pin")


def test_a_project_can_be_shown_as_a_pin(guild: Guild, pin: dict):
    assert new_project(guild, pin_id=pin["id"])["pin_id"] == pin["id"]


@EMPTY_TOTALS_ARE_404
def test_without_pins_the_list_is_empty(guild: Guild, no_pins: None):
    assert ok(guild.get("/pins")) == []
