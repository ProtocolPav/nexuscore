"""Joining and leaving, who is online, sessions and playtime."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers.activity import session
from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import OTHER_GUILDS_USERS, PLAYING_NOW, SESSION_FILTERS, UNKNOWN_IDS, WRONG_INPUT

GUILD = "/guilds/me"
NOW = datetime.now(timezone.utc)


# ---------- Joining and leaving ----------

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
def test_an_unknown_player_cant_connect(guild: Guild):
    refused(guild.post(f"{GUILD}/connection", {"thorny_id": 2_000_000_000, "type": "connect"}), 400)


@OTHER_GUILDS_USERS
def test_a_player_of_another_guild_cant_connect(guild: Guild, other_guild: Guild):
    refused(guild.post(f"{GUILD}/connection", {"thorny_id": other_guild.owner, "type": "connect"}), 400)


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
@pytest.mark.parametrize("paging", [{"page": 0}, {"page": -1}, {"page_size": 0}, {"page_size": -1}], ids=str)
def test_a_page_below_1_is_refused(guild: Guild, paging: dict):
    refused(guild.get(f"{GUILD}/sessions", **paging), 422)


def test_sessions_are_only_the_guilds_own(guild: Guild, other_guild: Guild, sessions: dict):
    assert played(other_guild) == []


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
