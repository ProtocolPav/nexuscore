"""The items that can be sold."""
import pytest

from tests.helpers.api import Guild, ok, refused

ITEMS = "/guilds/me/worlds/items"


@pytest.fixture
def item(guild: Guild) -> dict:
    guild.api.sql("DELETE FROM server.items")
    body = {"item_id": "minecraft:dirt", "value": 1.5, "max_uses": 10, "depreciation": 0.25}
    created = ok(guild.post(ITEMS, body), 201)
    assert created == {**body, "current_uses": 0}
    return created


def test_items(guild: Guild, item: dict):
    apple = ok(guild.post(ITEMS, {**item, "item_id": "minecraft:apple"}), 201)
    assert ok(guild.get(f"{ITEMS}/minecraft:dirt")) == item
    assert ok(guild.get(ITEMS)) == [apple, item]


def test_an_item_is_only_added_once(guild: Guild, item: dict):
    refused(guild.post(ITEMS, {**item, "value": 99}), 400)
    assert ok(guild.get(ITEMS)) == [item]


def test_using_an_item(guild: Guild, item: dict):
    assert ok(guild.patch(f"{ITEMS}/minecraft:dirt", {"current_uses": 3})) == {**item, "current_uses": 3}
    assert ok(guild.get(f"{ITEMS}/minecraft:dirt")) == {**item, "current_uses": 3}


def test_an_unknown_item_is_not_found(guild: Guild, item: dict):
    refused(guild.get(f"{ITEMS}/minecraft:stone"), 404, "item")
    refused(guild.patch(f"{ITEMS}/minecraft:stone", {"current_uses": 1}), 404, "item")


@pytest.mark.parametrize("fields", [{"item_id": "dirt"}, {"item_id": "Minecraft:Dirt"}, {"value": "a lot"}], ids=str)
def test_a_bad_item_is_refused(guild: Guild, item: dict, fields: dict):
    refused(guild.post(ITEMS, {**item, "item_id": "minecraft:stone", **fields}), 422)
