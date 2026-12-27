"""The guild itself, who is online, connections, interactions, playtime and leaderboards."""
from datetime import datetime, timedelta, timezone

import pytest

from src.models.auth import Scope
from tests.helpers.activity import interact, session
from tests.helpers.api import Guild, ok, refused, token
from tests.helpers.known_bugs import (
    FAR_AWAY_COORDINATES,
    OTHER_GUILDS_INTERACTIONS,
    OTHER_GUILDS_USERS,
    PLAYING_NOW,
    SESSION_FILTERS,
    UNKNOWN_IDS,
    WRONG_INPUT,
    XP_MULTIPLIER,
)
from tests.helpers.quests import accept, finish, new_quest

pytestmark = pytest.mark.usefixtures("test_database")

GUILD = "/guilds/me"
NOW = datetime.now(timezone.utc)


# ---------- The guild ----------

def test_a_new_guild(guild: Guild):
    guild_id = guild.guild_id + 1_000_000
    body = {"guild_id": guild_id, "name": "New guild"}
    created = ok(guild.post("/guilds", body), 201)
    assert (created["guild_id"], created["name"], created["active"], created["channels"]) == (
        guild_id, "New guild", True, [],
    )
    assert {feature["feature"] for feature in created["features"]} == {"profile", "levels", "basic"}
    assert ok(guild.api.request("GET", GUILD, headers=token(guild_id))) == created
    refused(guild.post("/guilds", body), 409, "guild")


def test_only_an_admin_can_add_a_guild(guild: Guild):
    others = token(guild.guild_id, [scope for scope in Scope if scope != Scope.ADMIN_GUILDS])
    refused(guild.api.request("POST", "/guilds", headers=others, json={"guild_id": 1, "name": "New"}), 403)


@pytest.mark.parametrize("changes", [
    {"name": "Changed"}, {"currency_name": "gems", "currency_emoji": ":gem:"}, {"level_up_message": "Up!"},
    {"join_message": "Hi", "leave_message": "Bye"}, {"xp_multiplier": 2}, {"active": False},
], ids=lambda changes: ", ".join(changes))
def test_an_edit_only_changes_what_is_sent(guild: Guild, other_guild: Guild, changes: dict):
    before, others = ok(guild.get(GUILD)), ok(other_guild.get(GUILD))
    assert ok(guild.patch(GUILD, changes)) == {**before, **changes}
    assert ok(guild.get(GUILD)) == {**before, **changes}
    assert ok(other_guild.get(GUILD)) == others


@XP_MULTIPLIER
def test_the_xp_multiplier_can_be_a_fraction(guild: Guild):
    ok(guild.patch(GUILD, {"xp_multiplier": 1.5}))
    assert ok(guild.get(GUILD))["xp_multiplier"] == 1.5


def test_a_guild_that_doesnt_exist_is_not_found(guild: Guild):
    refused(guild.api.request("GET", GUILD, headers=token(1)), 404, "guild")


def test_channels_and_features(guild: Guild):
    guild.api.sql("INSERT INTO guilds.channels (guild_id, channel_type, channel_id) VALUES ($1, 'logs', 5)",
                  guild.guild_id)
    guild.api.sql("INSERT INTO guilds.features (guild_id, feature) VALUES ($1, 'levels')", guild.guild_id)
    whole = ok(guild.get(GUILD))
    assert ok(guild.get(f"{GUILD}/channels")) == whole["channels"] == [{"channel_type": "logs", "channel_id": 5}]
    assert ok(guild.get(f"{GUILD}/features")) == whole["features"]
    assert [feature["feature"] for feature in whole["features"]] == ["levels"]


# ---------- Connecting ----------

def connect(guild: Guild, thorny_id: int, kind: str) -> dict:
    return ok(guild.post(f"{GUILD}/connection", {"thorny_id": thorny_id, "type": kind}), 201)


def test_joining_and_leaving_makes_a_session(guild: Guild):
    joined = connect(guild, guild.owner, "connect")
    [online] = ok(guild.get(f"{GUILD}/sessions", active=True))
    assert (online["start"], online["end"], online["duration"]) == (joined["time"], None, None)
    assert online["user"] == ok(guild.get(f"{GUILD}/users/{guild.owner}"))

    left = connect(guild, guild.owner, "disconnect")
    assert ok(guild.get(f"{GUILD}/sessions", active=True)) == []
    [finished] = ok(guild.get(f"{GUILD}/sessions"))
    assert (finished["start"], finished["end"]) == (joined["time"], left["time"])
    assert finished["duration"] > 0


def test_joining_twice_counts_once(guild: Guild):
    first, second = connect(guild, guild.owner, "connect"), connect(guild, guild.owner, "connect")
    assert (first["ignored"], second["ignored"]) == (False, True)
    [online] = ok(guild.get(f"{GUILD}/sessions"))
    assert online["start"] == first["time"]


def test_leaving_twice_counts_once(guild: Guild):
    connect(guild, guild.owner, "connect")
    first, second = connect(guild, guild.owner, "disconnect"), connect(guild, guild.owner, "disconnect")
    assert (first["ignored"], second["ignored"]) == (False, True)
    [finished] = ok(guild.get(f"{GUILD}/sessions"))
    assert finished["end"] == first["time"]


def test_an_unknown_kind_of_connection_is_refused(guild: Guild):
    refused(guild.post(f"{GUILD}/connection", {"thorny_id": guild.owner, "type": "teleport"}), 422)


@UNKNOWN_IDS
@pytest.mark.parametrize("path,fields", [
    ("connection", {"type": "connect"}),
    ("interaction", {"type": "mine", "coordinates": [0, 0, 0], "reference": "minecraft:dirt", "mainhand": None,
                     "dimension": "minecraft:overworld"}),
], ids=["connection", "interaction"])
def test_an_unknown_player_cant_do_anything(guild: Guild, path: str, fields: dict):
    refused(guild.post(f"{GUILD}/{path}", {"thorny_id": 2_000_000_000, **fields}), 400)


@OTHER_GUILDS_USERS
@pytest.mark.parametrize("path,fields", [
    ("connection", {"type": "connect"}),
    ("interaction", {"type": "mine", "coordinates": [0, 0, 0], "reference": "minecraft:dirt", "mainhand": None,
                     "dimension": "minecraft:overworld"}),
], ids=["connection", "interaction"])
def test_a_player_of_another_guild_cant_do_anything(guild: Guild, other_guild: Guild, path: str, fields: dict):
    refused(guild.post(f"{GUILD}/{path}", {"thorny_id": other_guild.owner, **fields}), 400)


# ---------- Who is online ----------

def test_who_is_online(guild: Guild, other_guild: Guild):
    steve = guild.new_player("steve", whitelist="Steve", location=[1, 2, 3], dimension="minecraft:nether", xuid="42")
    session(guild, steve, NOW - timedelta(minutes=5))
    session(guild, guild.owner, NOW - timedelta(hours=1), seconds=60)
    [online] = ok(guild.get(f"{GUILD}/online"))
    assert datetime.fromisoformat(online.pop("session")) == NOW - timedelta(minutes=5)
    assert online.pop("user_id")
    assert online == {"thorny_id": steve, "username": "steve", "whitelist": "Steve", "location": [1, 2, 3],
                      "dimension": "minecraft:nether", "hidden": False, "xuid": "42"}
    assert ok(other_guild.get(f"{GUILD}/online")) == []


@PLAYING_NOW
def test_a_player_without_a_location_can_be_online(guild: Guild):
    """Everyone who joins for the first time."""
    session(guild, guild.new_player("steve", whitelist="Steve"), NOW - timedelta(minutes=5))
    assert [online["username"] for online in ok(guild.get(f"{GUILD}/online"))] == ["steve"]


# ---------- Sessions ----------

@pytest.fixture
def sessions(guild: Guild) -> dict[str, str]:
    """The name of each session by when it started. Each finished one took an hour."""
    names = {}
    for name, start, seconds in [("old", NOW - timedelta(hours=10), 3600), ("late", NOW - timedelta(hours=5), 3600),
                                 ("now", NOW - timedelta(hours=1), None)]:
        session(guild, guild.new_player(name), start, seconds)
        names[start.isoformat()] = name
    return names


def played(guild: Guild, **filters) -> list[str]:
    return [found["user"]["username"] for found in ok(guild.get(f"{GUILD}/sessions", **filters))]


def hours_ago(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat()


@pytest.mark.parametrize("filters,names", [
    ({}, ["now", "late", "old"]),
    ({"active": True}, ["now"]),
    pytest.param({"active": False}, ["late", "old"], marks=SESSION_FILTERS),
    # Whoever was online at any moment in between
    ({"time_start": hours_ago(4.5)}, ["now", "late"]),
    ({"time_end": hours_ago(4.5)}, ["late", "old"]),
    ({"time_start": hours_ago(9.5), "time_end": hours_ago(4.5)}, ["late", "old"]),
    ({"time_start": hours_ago(8), "time_end": hours_ago(6)}, []),
    pytest.param({"time_start": hours_ago(4.5), "time_end": hours_ago(0)}, ["now", "late"], marks=SESSION_FILTERS),
    ({"page_size": 1}, ["now"]),
    ({"page_size": 1, "page": 3}, ["old"]),
    ({"page_size": 1, "page": 4}, []),
], ids=["all", "online", "not online", "since", "until", "between", "between, nobody", "between, still online",
        "first page", "last page", "after the last page"])
def test_session_filters(guild: Guild, sessions: dict, filters: dict, names: list[str]):
    assert played(guild, **filters) == names


@WRONG_INPUT
@pytest.mark.parametrize("path", ["sessions", "interactions"])
@pytest.mark.parametrize("paging", [{"page": 0}, {"page": -1}, {"page_size": 0}, {"page_size": -1}], ids=str)
def test_a_page_below_1_is_refused(guild: Guild, path: str, paging: dict):
    refused(guild.get(f"{GUILD}/{path}", **paging), 422)


def test_sessions_are_only_the_guilds_own(guild: Guild, other_guild: Guild, sessions: dict):
    assert played(other_guild) == []


# ---------- Interactions ----------

INTERACTION = {"type": "mine", "coordinates": [10, -60, 20], "reference": "minecraft:stone",
               "mainhand": "minecraft:iron_pickaxe", "dimension": "minecraft:overworld"}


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


@OTHER_GUILDS_INTERACTIONS
def test_interactions_are_only_the_guilds_own(guild: Guild, other_guild: Guild, happened: dict[int, str]):
    assert ok(other_guild.get(f"{GUILD}/interactions")) == []


# ---------- Playtime ----------

@pytest.fixture
def no_other_sessions(guild: Guild) -> None:
    guild.api.sql("DELETE FROM events.connections")


def test_guild_playtime(guild: Guild, no_other_sessions: None):
    today = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    steve = guild.new_player()
    session(guild, guild.owner, today - timedelta(days=1), seconds=100)
    session(guild, guild.owner, today - timedelta(hours=20), seconds=200)
    session(guild, steve, today - timedelta(hours=10), seconds=300)
    session(guild, steve, today - timedelta(days=800), seconds=1000)

    playtime = ok(guild.get(f"{GUILD}/playtime"))
    assert (playtime["total_playtime"], playtime["total_unique_players"]) == (1600, 2)

    days = playtime["daily_playtime"]
    assert [day["day"] for day in days] == [(today - timedelta(days=ago)).date().isoformat() for ago in range(14)]
    yesterday = days[1]
    assert (yesterday["total"], yesterday["unique_players"], yesterday["total_sessions"],
            yesterday["average_playtime_per_session"]) == (600, 2, 3, 200)
    assert sum(day["total"] for day in days) == 600

    assert (len(playtime["weekly_playtime"]), len(playtime["monthly_playtime"])) == (8, 13)
    assert sum(week["total"] for week in playtime["weekly_playtime"]) == 600
    assert sum(month["total"] for month in playtime["monthly_playtime"]) == 600


def test_a_guild_without_players_has_no_playtime(guild: Guild, no_other_sessions: None):
    playtime = ok(guild.get(f"{GUILD}/playtime"))
    assert (playtime["total_playtime"], playtime["total_unique_players"]) == (0, 0)
    assert {day["total"] for day in playtime["daily_playtime"]} == {0}


@OTHER_GUILDS_USERS
def test_guild_playtime_is_only_the_guilds_own(guild: Guild, other_guild: Guild, no_other_sessions: None):
    session(other_guild, other_guild.owner, NOW - timedelta(days=2), seconds=100)
    playtime = ok(guild.get(f"{GUILD}/playtime"))
    assert sum(day["total"] for day in playtime["daily_playtime"]) == 0


# ---------- Leaderboards ----------

def leaderboard(guild: Guild, name: str) -> list[tuple[int, float]]:
    board = ok(guild.get(f"{GUILD}/leaderboard/{name}"))["leaderboard"]
    return [(entry["thorny_id"], entry["value"]) for entry in board]


@pytest.mark.parametrize("name,field", [("currency", "balance"), ("levels", "level")])
def test_leaderboards_of_users(guild: Guild, other_guild: Guild, name: str, field: str):
    first, second = guild.new_player(**{field: 50}), guild.new_player(**{field: 20})
    guild.new_player(**{field: 99, "active": False})
    other_guild.new_player(**{field: 99})
    assert leaderboard(guild, name) == [(first, 50), (second, 20), (guild.owner, 0)]


def test_the_playtime_leaderboard_is_for_one_month(guild: Guild, other_guild: Guild):
    march = datetime(2026, 3, 1, tzinfo=timezone.utc)
    steve, left = guild.new_player(), guild.new_player(active=False)
    session(guild, guild.owner, march, seconds=100)
    session(guild, steve, march + timedelta(days=30, hours=23), seconds=300)
    session(guild, steve, march - timedelta(seconds=1), seconds=5000)
    session(guild, guild.owner, march + timedelta(days=31, seconds=1), seconds=5000)
    session(guild, left, march, seconds=5000)
    session(other_guild, other_guild.owner, march, seconds=5000)

    assert leaderboard(guild, "playtime/2026-03-01") == [(steve, 300), (guild.owner, 100)]
    assert leaderboard(guild, "playtime/2026-05-01") == []


def test_the_playtime_leaderboard_works_in_december(guild: Guild):
    session(guild, guild.owner, datetime(2025, 12, 31, 12, tzinfo=timezone.utc), seconds=100)
    assert leaderboard(guild, "playtime/2025-12-01") == [(guild.owner, 100)]


@PLAYING_NOW
def test_the_playtime_leaderboard_works_while_someone_plays_for_the_first_time_that_month(guild: Guild):
    session(guild, guild.owner, datetime(2026, 3, 1, 12, tzinfo=timezone.utc))
    steve = guild.new_player()
    session(guild, steve, datetime(2026, 3, 1, 12, tzinfo=timezone.utc), seconds=100)
    assert leaderboard(guild, "playtime/2026-03-01")[0] == (steve, 100)


def test_a_month_that_doesnt_exist_is_refused(guild: Guild):
    refused(guild.get(f"{GUILD}/leaderboard/playtime/2026-13-01"), 422)


def test_the_quest_leaderboard_counts_completed_quests(guild: Guild, other_guild: Guild):
    steve = guild.new_player()
    quest = new_quest(guild)
    for status in ("completed", "completed", "failed", "abandoned"):
        finish(guild, accept(guild, steve, quest), status)
    finish(guild, accept(guild, guild.owner, quest))
    accept(guild, guild.owner, quest)
    assert leaderboard(guild, "quests") == [(steve, 2), (guild.owner, 1)]
    assert leaderboard(other_guild, "quests") == []


def test_dailies_dont_count_on_the_quest_leaderboard(guild: Guild):
    quest = new_quest(guild)
    finish(guild, accept(guild, guild.owner, quest))
    guild.api.sql("UPDATE quests_v3.quest SET quest_type = 'daily' WHERE quest_id = $1", quest["quest_id"])
    assert leaderboard(guild, "quests") == []
