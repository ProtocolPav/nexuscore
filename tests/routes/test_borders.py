"""The borders of the world."""
import pytest

from tests.helpers.api import Guild, ok, refused

WORLD = "/guilds/me/worlds"


@pytest.fixture
def world(guild: Guild) -> dict:
    guild.api.sql("""
        INSERT INTO server.world (guild_id, overworld_border, nether_border, end_border) VALUES ($1, 1000, 500, 250)
    """, guild.guild_id)
    return ok(guild.get(WORLD))


def test_borders(guild: Guild, world: dict):
    assert world == {"guild_id": guild.guild_id, "overworld_border": 1000, "nether_border": 500, "end_border": 250}


@pytest.mark.parametrize("changes", [{"overworld_border": 1500.5}, {"nether_border": 1, "end_border": 2}], ids=str)
def test_an_edit_only_changes_what_is_sent(guild: Guild, world: dict, changes: dict):
    assert ok(guild.patch(WORLD, changes)) == {**world, **changes}
    assert ok(guild.get(WORLD)) == {**world, **changes}


def test_a_guild_only_sees_its_own_world(guild: Guild, other_guild: Guild, world: dict):
    refused(other_guild.get(WORLD), 404, "world")
    refused(other_guild.patch(WORLD, {"end_border": 1}), 404, "world")
    assert ok(guild.get(WORLD)) == world
