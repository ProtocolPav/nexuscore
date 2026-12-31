"""Statistics of a quest and of rewards, from small examples worked out by hand."""
from datetime import datetime, timedelta, timezone

import pytest

from src.services.quest import _build_histogram
from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import NOT_REACHED_COUNTS_AS_FAILED
from tests.helpers.quests import QUESTS, accept, item, kill, mine, new_quest, nugs, objective, reached, save

START = datetime(2026, 3, 10, 12, tzinfo=timezone.utc)


def play(guild: Guild, thorny_id: int, quest: dict, status: str, *objectives: tuple, day: int = 0,
         start: datetime = START) -> dict:
    """
    One attempt. Each objective is its status, and the second it started and ended after the start of the quest.
    """
    progress = accept(guild, thorny_id, quest)
    guild.api.sql("UPDATE quests_v3.quest_progress SET accept_time = $2 WHERE progress_id = $1",
                  progress["progress_id"], start + timedelta(days=day))

    def at(second: int | None) -> str | None:
        return None if second is None else (start + timedelta(days=day, seconds=second)).isoformat()

    ends = [end for _, _, end in objectives if end is not None]
    ok(save(guild, progress, *[
        {**(count if state == "completed" else {}), "objective_id": count["objective_id"], "status": state,
         "start_time": at(started), "end_time": at(ended)}
        for count, (state, started, ended) in zip(reached(guild, progress), objectives)
    ], status=status, end_time=at(max(ends)) if ends and status != "active" else None))
    return progress


def statistics(guild: Guild, quest: dict) -> dict:
    return ok(guild.get(f"{QUESTS}/{quest['quest_id']}/statistics"))


@pytest.fixture
def quest(guild: Guild) -> dict:
    return new_quest(guild, objective(kill()), objective(mine(), order=1), start_time="2026-03-01T00:00:00Z")


@pytest.fixture
def played(guild: Guild, quest: dict) -> dict:
    """
    Six attempts by five players:

    1. Completed in 180 seconds: 60 and 120
    2. The same player again a day later, in 300 seconds: 100 and 200
    3. Failed the first objective. The game marks the second as failed too, without a start
    4. Did the first in 40 seconds, and dropped the quest on the second
    5. Playing the first
    6. Hasn't started
    """
    again, failed, dropped, playing, waiting = [guild.new_player() for _ in range(5)]
    play(guild, again, quest, "completed", ("completed", 0, 60), ("completed", 60, 180))
    play(guild, again, quest, "completed", ("completed", 0, 100), ("completed", 100, 300), day=1)
    play(guild, failed, quest, "failed", ("failed", 0, 50), ("failed", None, 50))
    play(guild, dropped, quest, "abandoned", ("completed", 0, 40), ("abandoned", 40, 90))
    play(guild, playing, quest, "active", ("active", 0, None))
    play(guild, waiting, quest, "active", day=1)
    return quest


def test_a_quest_nobody_accepted(guild: Guild, quest: dict):
    stats = statistics(guild, quest)
    assert (stats["quest_id"], stats["title"], stats["quest_type"]) == (quest["quest_id"], "Test quest", "side")
    for field in ("total_accepts", "total_pending", "total_playing", "total_started", "total_completed",
                  "total_failed", "total_abandoned", "unique_players", "repeat_attempt_players",
                  "completion_rate", "started_rate"):
        assert stats[field] == 0
    for field in ("avg", "median"):
        assert stats[f"{field}_completion_time_seconds"] is None
    assert stats["fastest_completion_seconds"] is stats["slowest_completion_seconds"] is None
    assert stats["completion_time_histogram"] == stats["daily_activity"] == []
    assert [(o["players_reached"], o["completion_rate"], o["avg_time_seconds"]) for o in stats["objectives"]] == [
        (0, 0, None), (0, 0, None),
    ]


def test_totals(guild: Guild, played: dict):
    stats = statistics(guild, played)
    assert {name: stats[f"total_{name}"] for name in
            ("accepts", "pending", "playing", "started", "completed", "failed", "abandoned")} == {
        "accepts": 6, "pending": 1, "playing": 1, "started": 5, "completed": 2, "failed": 1, "abandoned": 1,
    }
    assert stats["completion_rate"] == pytest.approx(2 / 6)
    assert stats["started_rate"] == pytest.approx(5 / 6)


def test_players_are_counted_once(guild: Guild, played: dict):
    stats = statistics(guild, played)
    assert (stats["unique_players"], stats["repeat_attempt_players"]) == (5, 1)


def test_completion_times(guild: Guild, played: dict):
    stats = statistics(guild, played)
    assert (stats["avg_completion_time_seconds"], stats["median_completion_time_seconds"]) == (240, 240)
    assert (stats["fastest_completion_seconds"], stats["slowest_completion_seconds"]) == (180, 300)
    buckets = stats["completion_time_histogram"]
    assert (buckets[0]["bucket_start_seconds"], buckets[-1]["bucket_end_seconds"]) == (180, 300)
    assert [bucket["count"] for bucket in buckets] == [1, 0, 0, 0, 0, 0, 0, 0, 0, 1]


def test_the_first_objective(guild: Guild, played: dict):
    first, _ = statistics(guild, played)["objectives"]
    assert (first["order_index"], first["description"]) == (0, "Objective 0")
    assert [first[f"players_{name}"] for name in ("reached", "completed", "failed", "abandoned")] == [5, 3, 1, 0]
    assert (first["completion_rate"], first["failure_rate"], first["abandon_rate"], first["drop_rate"]) == (
        pytest.approx(3 / 5), pytest.approx(1 / 5), 0, pytest.approx(1 / 5),
    )
    # 60, 100 and 40 seconds
    assert (first["avg_time_seconds"], first["median_time_seconds"]) == (66, 60)


@NOT_REACHED_COUNTS_AS_FAILED
def test_an_objective_counts_from_when_a_player_started_it(guild: Guild, played: dict):
    _, second = statistics(guild, played)["objectives"]
    assert [second[f"players_{name}"] for name in ("reached", "completed", "failed", "abandoned")] == [3, 2, 0, 1]
    assert (second["completion_rate"], second["drop_rate"]) == (pytest.approx(2 / 3), pytest.approx(1 / 3))
    # 120 and 200 seconds
    assert second["avg_time_seconds"] == 160


def test_every_day_is_counted_by_when_a_quest_was_accepted(guild: Guild, played: dict):
    assert statistics(guild, played)["daily_activity"] == [
        {"date": "2026-03-10", "accepts": 4, "completions": 1, "failures": 1, "abandonments": 1},
        {"date": "2026-03-11", "accepts": 2, "completions": 1, "failures": 0, "abandonments": 0},
    ]


def test_statistics_only_count_their_own_quest(guild: Guild, played: dict):
    other = new_quest(guild)
    accept(guild, guild.owner, other)
    assert statistics(guild, other)["total_accepts"] == 1
    assert statistics(guild, played)["total_accepts"] == 6


def test_statistics_of_an_unknown_or_another_guilds_quest(guild: Guild, other_guild: Guild, quest: dict):
    refused(guild.get(f"{QUESTS}/2000000000/statistics"), 404)
    refused(other_guild.get(f"{QUESTS}/{quest['quest_id']}/statistics"), 404)


# ---------- Histogram ----------

def test_a_histogram_counts_every_time_once():
    times = [10.0, 20.0, 20.5, 55.0, 99.9, 110.0]
    buckets = _build_histogram(times)
    assert len(buckets) == 10
    assert sum(bucket.count for bucket in buckets) == len(times)
    assert all(bucket.bucket_end_seconds == following.bucket_start_seconds
               for bucket, following in zip(buckets, buckets[1:]))


def test_a_histogram_of_equal_times_has_one_bucket():
    [bucket] = _build_histogram([42.0, 42.0])
    assert (bucket.bucket_start_seconds, bucket.bucket_end_seconds, bucket.count) == (42, 42, 2)


def test_a_histogram_of_nothing_is_empty():
    assert _build_histogram([]) == []


# ---------- Rewards ----------

REWARDS = f"{QUESTS}/rewards/statistics"


@pytest.fixture
def rewarded(guild: Guild) -> dict:
    """10 nugs for the first objective and 2 diamonds for the second, given 5 and 40 days ago."""
    now = datetime.now(timezone.utc)
    quest = new_quest(guild, objective(rewards=[nugs(10)]), objective(order=1, rewards=[item("diamond", 2)]))
    one, two = guild.new_player(), guild.new_player()
    done = ("completed", 0, 60)
    play(guild, one, quest, "completed", done, done, start=now - timedelta(days=5))
    play(guild, two, quest, "failed", done, ("failed", 60, 90), start=now - timedelta(days=5))
    play(guild, one, quest, "completed", done, done, start=now - timedelta(days=40))
    return quest


def given(guild: Guild, **filters) -> dict:
    return {reward["item"]: reward for reward in ok(guild.get(REWARDS, **filters))["rewards"]}


def test_a_reward_is_given_when_its_objective_is_completed(guild: Guild, rewarded: dict):
    rewards = given(guild)
    assert set(rewards) == {None, "minecraft:diamond"}
    fields = ("total_amount", "total_grants", "recent_amount", "recent_grants", "recent_players", "baseline_amount")
    assert [rewards[None][field] for field in fields] == [30, 3, 20, 2, 2, pytest.approx(10 / 3)]
    assert [rewards["minecraft:diamond"][field] for field in fields] == [4, 2, 2, 1, 1, pytest.approx(2 / 3)]


def test_rewards_per_week(guild: Guild, rewarded: dict):
    weeks = [week["amount"] for week in given(guild, weeks=6)[None]["weekly"]]
    # 40 days ago is in the oldest of six weeks, 5 days ago in the newest
    assert weeks == [10, 0, 0, 0, 0, 20]
    assert given(guild, weeks=0)[None]["weekly"] == []


def test_the_recent_window_can_be_changed(guild: Guild, rewarded: dict):
    assert given(guild, window_days=60)[None]["recent_amount"] == 30
    assert given(guild, window_days=1)[None]["recent_amount"] == 0
    assert given(guild, baseline_windows=0)[None]["baseline_amount"] is None


def test_rewards_can_be_filtered(guild: Guild, rewarded: dict):
    assert set(given(guild, items=["minecraft:diamond"])) == {"minecraft:diamond"}
    assert given(guild, quest_types=["story"]) == {}
    assert len(given(guild, quest_types=["side"])) == 2


def test_how_large_nug_rewards_usually_are(guild: Guild):
    new_quest(guild, objective(rewards=[nugs(10)]), objective(order=1, rewards=[nugs(20)]))
    new_quest(guild, objective(rewards=[nugs(60)]), quest_type="story")
    new_quest(guild, objective(rewards=[item()]), quest_type="weekly")
    sizes = ok(guild.get(REWARDS))["balance_distribution"]
    assert (sizes["objective_median"], sizes["objective_max"], sizes["objectives"]) == (20, 60, 3)
    assert [(t["quest_type"], t["median_total"], t["quests"]) for t in sizes["by_quest_type"]] == [
        ("side", 30, 1), ("story", 60, 1),
    ]


def test_reward_statistics_of_a_guild_without_quests(guild: Guild, other_guild: Guild, rewarded: dict):
    empty = ok(other_guild.get(REWARDS))
    assert empty["rewards"] == []
    assert (empty["balance_distribution"]["objectives"], empty["balance_distribution"]["objective_max"]) == (0, None)


@pytest.mark.parametrize("filters", [
    {"window_days": 0}, {"window_days": 366}, {"baseline_windows": -1}, {"weeks": 53}, {"distribution_days": 0},
], ids=str)
def test_impossible_windows_are_refused(guild: Guild, filters: dict):
    refused(guild.get(REWARDS, **filters), 422)
