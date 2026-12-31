"""The leaderboards."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers.activity import session
from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import PLAYING_NOW
from tests.helpers.quests import accept, finish, new_quest

GUILD = "/guilds/me"
NOW = datetime.now(timezone.utc)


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
