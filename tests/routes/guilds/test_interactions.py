"""What players did in the game."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers.activity import interact
from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import (
    FAR_AWAY_COORDINATES,
    OTHER_GUILDS_INTERACTIONS,
    OTHER_GUILDS_USERS,
    UNKNOWN_IDS,
    WRONG_INPUT,
)

GUILD = "/guilds/me"
NOW = datetime.now(timezone.utc)

INTERACTION = {"type": "mine", "coordinates": [10, -60, 20], "reference": "minecraft:stone",
               "mainhand": "minecraft:iron_pickaxe", "dimension": "minecraft:overworld"}


def hours_ago(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat()


def test_an_interaction_is_saved_as_sent(guild: Guild):
    created = ok(guild.post(f"{GUILD}/interaction", {"thorny_id": guild.owner, **INTERACTION}), 201)
    assert {field: created[field] for field in INTERACTION} == INTERACTION
    assert ok(guild.get(f"{GUILD}/interactions", thorny_ids=[guild.owner])) == [created]


@pytest.mark.parametrize("fields", [
    {"mainhand": None}, {"type": "die", "reference": "Some Player"}, {"type": "scriptevent", "reference": "ev:ring"},
], ids=["empty hand", "killed by a player", "scriptevent"])
def test_other_interactions_that_are_fine(guild: Guild, fields: dict):
    created = ok(guild.post(f"{GUILD}/interaction", {"thorny_id": guild.owner, **INTERACTION, **fields}), 201)
    assert {field: created[field] for field in fields} == fields


@pytest.mark.parametrize("fields", [
    {"type": "swim"}, {"coordinates": [1, 2]}, {"coordinates": [0.5, 1, 1]}, {"reference": "stone!"},
    {"dimension": ""}, {"thorny_id": None},
], ids=str)
def test_a_bad_interaction_is_refused(guild: Guild, fields: dict):
    refused(guild.post(f"{GUILD}/interaction", {"thorny_id": guild.owner, **INTERACTION, **fields}), 422)


@UNKNOWN_IDS
def test_an_unknown_player_cant_do_anything(guild: Guild):
    refused(guild.post(f"{GUILD}/interaction", {"thorny_id": 2_000_000_000, **INTERACTION}), 400)


@OTHER_GUILDS_USERS
def test_a_player_of_another_guild_cant_do_anything(guild: Guild, other_guild: Guild):
    refused(guild.post(f"{GUILD}/interaction", {"thorny_id": other_guild.owner, **INTERACTION}), 400)


@FAR_AWAY_COORDINATES
def test_an_interaction_can_be_far_away(guild: Guild):
    ok(guild.post(f"{GUILD}/interaction", {"thorny_id": guild.owner, **INTERACTION,
                                           "coordinates": [40_000, 64, -40_000]}), 201)


@pytest.fixture
def happened(guild: Guild) -> dict[int, str]:
    """The name of each interaction by its id."""
    player = guild.new_player()
    return {interact(guild, thorny_id, action, reference, NOW - timedelta(hours=hours), place, dimension): name
            for name, thorny_id, action, reference, hours, place, dimension in [
        ("stone", guild.owner, "mine", "minecraft:stone", 5, (0, 0, 0), "minecraft:overworld"),
        ("ore", player, "mine", "minecraft:iron_ore", 4, (5, 10, 5), "minecraft:overworld"),
        ("zombie", player, "kill", "minecraft:zombie", 3, (-50, 64, 0), "minecraft:overworld"),
        ("blaze", player, "kill", "minecraft:blaze", 2, (5, 10, 5), "minecraft:nether"),
    ]}


def found(guild: Guild, happened: dict[int, str], **filters) -> list[str]:
    return [happened[row["interaction_id"]] for row in ok(guild.get(f"{GUILD}/interactions", **filters))
            if row["interaction_id"] in happened]


@pytest.mark.parametrize("filters,names", [
    ({}, ["blaze", "zombie", "ore", "stone"]),
    ({"interaction_types": ["mine"]}, ["ore", "stone"]),
    ({"interaction_types": ["mine", "kill"], "dimensions": ["minecraft:nether"]}, ["blaze"]),
    ({"references": ["minecraft:STONE", "minecraft:zombie"]}, ["zombie", "stone"]),
    ({"references": ["%ore"]}, ["ore"]),
    ({"coordinates": [5, 10, 5]}, ["blaze", "ore"]),
    ({"coordinates": [0, 0, 0], "coordinates_end": [5, 10, 5]}, ["blaze", "ore", "stone"]),
    ({"coordinates": [-60, 0, 0], "coordinates_end": [0, 100, 0]}, ["zombie", "stone"]),
    ({"time_start": hours_ago(3.5)}, ["blaze", "zombie"]),
    ({"time_end": hours_ago(3.5)}, ["ore", "stone"]),
    ({"time_start": hours_ago(4.5), "time_end": hours_ago(2.5)}, ["zombie", "ore"]),
], ids=str)
def test_interaction_filters(guild: Guild, happened: dict[int, str], filters: dict, names: list[str]):
    assert found(guild, happened, **filters) == names


def test_interactions_of_one_player_in_pages(guild: Guild, happened: dict[int, str]):
    assert found(guild, happened, thorny_ids=[guild.owner]) == ["stone"]
    assert found(guild, happened, page_size=1) == ["blaze"]
    assert found(guild, happened, page_size=1, page=2) == ["zombie"]


@WRONG_INPUT
@pytest.mark.parametrize("paging", [{"page": 0}, {"page": -1}, {"page_size": 0}, {"page_size": -1}], ids=str)
def test_a_page_below_1_is_refused(guild: Guild, paging: dict):
    refused(guild.get(f"{GUILD}/interactions", **paging), 422)


@OTHER_GUILDS_INTERACTIONS
def test_interactions_are_only_the_guilds_own(guild: Guild, other_guild: Guild, happened: dict[int, str]):
    assert ok(other_guild.get(f"{GUILD}/interactions")) == []
