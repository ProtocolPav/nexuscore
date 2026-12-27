"""Asking for a Rollback, computing it, and what comes back. The calculations are in test_rollback.py."""
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

import pytest

from src.dependencies.database import db
from src.dependencies.services import build_rollback_service
from src.settings import settings
from src.utils.rollback import cutoff_for
from src.utils.rollback_queue import rollback_queue
from tests.helpers.activity import interact, session
from tests.helpers.api import Guild, ok, refused
from tests.helpers.quests import accept, finish, new_quest

pytestmark = pytest.mark.usefixtures("test_database")

YEAR = settings.ROLLBACK_DATA_UNTIL.year
ROLLBACK = f"/guilds/me/rollback/{YEAR}"
NEW_YEAR = datetime(YEAR, 1, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def empty_queue() -> Iterator[None]:
    """Nothing computes in the background here, so a queued Rollback would stay in line for the next test."""
    yield
    while rollback_queue._waiting:
        rollback_queue._waiting.popleft()
        rollback_queue._queue.get_nowait()


def player_path(thorny_id: int) -> str:
    return f"{ROLLBACK}/users/{thorny_id}"


def compute(guild: Guild, thorny_id: int) -> None:
    """What a worker does with a queued Rollback."""
    guild.api.run(build_rollback_service(db).compute_player((guild.guild_id, thorny_id, YEAR)))


def compute_server(guild: Guild) -> None:
    cutoff = cutoff_for(YEAR, settings.ROLLBACK_DATA_UNTIL, datetime.now(timezone.utc).date())
    guild.api.run(build_rollback_service(db).ensure_baseline(guild.guild_id, YEAR, cutoff))


@pytest.fixture
def steve(guild: Guild) -> int:
    """Played two hours on 1 January, and did a few things. The owner did less."""
    thorny_id = guild.new_player("steve", gamertag="Steve")
    session(guild, thorny_id, NEW_YEAR + timedelta(hours=10), seconds=7200)
    session(guild, guild.owner, NEW_YEAR + timedelta(hours=10), seconds=60)
    # Last year doesn't count
    session(guild, thorny_id, NEW_YEAR - timedelta(days=5), seconds=9000)
    for action, reference, times in [("mine", "minecraft:stone", 3), ("place", "minecraft:dirt", 2),
                                     ("kill", "minecraft:zombie", 1), ("die", "minecraft:zombie", 1)]:
        for _ in range(times):
            interact(guild, thorny_id, action, reference, NEW_YEAR + timedelta(hours=11))
    interact(guild, thorny_id, "mine", "minecraft:stone", NEW_YEAR - timedelta(days=5))
    return thorny_id


# ---------- One player ----------

def test_asking_for_a_rollback_queues_it_once(guild: Guild, steve: int):
    first = ok(guild.get(player_path(steve)), 202)
    assert (first["status"], first["position"], first["progress"], first["error"]) == ("queued", 1, 0, None)
    assert ok(guild.get(player_path(steve)), 202) == first
    assert ok(guild.get(player_path(guild.owner)), 202)["position"] == 2


def test_a_rollback_can_be_computed_ahead_of_time(guild: Guild, steve: int):
    queued = ok(guild.post(f"{player_path(steve)}/compute"), 202)
    assert (queued["status"], queued["position"]) == ("queued", 1)
    compute(guild, steve)
    assert ok(guild.post(f"{player_path(steve)}/compute"), 202)["status"] == "ready"


def test_a_finished_rollback(guild: Guild, steve: int):
    ok(guild.get(player_path(steve)), 202)
    compute(guild, steve)
    rollback = ok(guild.get(player_path(steve)))

    assert (rollback["year"], rollback["thorny_id"], rollback["gamertag"]) == (YEAR, steve, "Steve")
    assert rollback["view"] == {"opened_at": None, "completed_at": None, "shared_at": None}
    assert rollback["title"]["key"] and rollback["banner"]

    data = rollback["data"]
    assert (data["playtime"]["total_seconds"], data["playtime"]["sessions"], data["playtime"]["days_played"]) == (
        7200, 1, 1,
    )
    assert (data["mining"]["blocks_mined"], data["building"]["blocks_placed"]) == (3, 2)
    assert (data["bestiary"]["kills"], data["deaths"]["deaths"]) == (1, 1)


def test_quests_in_a_rollback(guild: Guild, steve: int):
    progress = finish(guild, accept(guild, steve, new_quest(guild)))
    guild.api.sql("""
        UPDATE quests_v3.quest_progress SET accept_time = $2, end_time = $2 WHERE progress_id = $1
    """, progress["progress_id"], NEW_YEAR + timedelta(days=1))
    ok(guild.get(player_path(steve)), 202)
    compute(guild, steve)
    assert ok(guild.get(player_path(steve)))["data"]["quests"]["completed"] == 1


def test_a_player_who_did_nothing_has_a_rollback(guild: Guild):
    ok(guild.get(player_path(guild.owner)), 202)
    compute(guild, guild.owner)
    rollback = ok(guild.get(player_path(guild.owner)))
    assert (rollback["title"]["key"], rollback["data"]["playtime"]["total_seconds"]) == ("fresh_spawn", 0)
    assert rollback["hidden"]


def test_a_public_page_never_queues(guild: Guild, steve: int):
    refused(guild.get(player_path(steve), queue=False), 404, "rollback")
    assert rollback_queue.position((guild.guild_id, steve, YEAR)) is None
    ok(guild.get(player_path(steve)), 202)
    refused(guild.get(player_path(steve), queue=False), 404, "rollback")
    compute(guild, steve)
    assert ok(guild.get(player_path(steve), queue=False)) == ok(guild.get(player_path(steve)))


def test_an_unknown_or_another_guilds_player_is_not_found(guild: Guild, other_guild: Guild):
    for thorny_id in (2_000_000_000, other_guild.owner):
        refused(guild.get(player_path(thorny_id)), 404, "user")
        refused(guild.post(f"{player_path(thorny_id)}/compute"), 404, "user")
        refused(guild.post(f"{player_path(thorny_id)}/view", {"event": "opened"}), 404, "user")


@pytest.mark.parametrize("year", [2020, 2100])
def test_a_year_without_data_is_not_found(guild: Guild, year: int):
    refused(guild.get(f"/guilds/me/rollback/{year}"), 404, "rollback")
    refused(guild.get(f"/guilds/me/rollback/{year}/users/{guild.owner}"), 404, "rollback")


# ---------- Views ----------

def test_only_the_first_view_counts(guild: Guild, steve: int):
    def view(event: str) -> dict:
        return ok(guild.post(f"{player_path(steve)}/view", {"event": event}))

    opened = view("opened")
    assert opened["opened_at"] and opened["completed_at"] is opened["shared_at"] is None
    assert view("opened") == opened
    shared = view("shared")
    assert shared["opened_at"] == opened["opened_at"] and shared["shared_at"]

    ok(guild.get(player_path(steve)), 202)
    compute(guild, steve)
    assert ok(guild.get(player_path(steve)))["view"] == shared


def test_an_unknown_view_is_refused(guild: Guild):
    refused(guild.post(f"{player_path(guild.owner)}/view", {"event": "closed"}), 422)


# ---------- The server ----------

def test_the_server_rollback(guild: Guild, other_guild: Guild, steve: int):
    session(other_guild, other_guild.owner, NEW_YEAR + timedelta(hours=10), seconds=5000)
    compute_server(guild)
    server = ok(guild.get(ROLLBACK))
    assert (server["year"], server["players"], server["hall"]) == (YEAR, 2, [])
    totals = server["totals"]
    assert {name: totals[name] for name in ("playtime_seconds", "blocks_mined", "blocks_placed", "kills",
                                            "deaths")} == {
        "playtime_seconds": 7260, "blocks_mined": 3, "blocks_placed": 2, "kills": 1, "deaths": 1,
    }
    assert server["busiest_day"] == {"date": f"{YEAR}-01-01", "players": 2}


def test_the_server_rollback_is_computed_when_someone_asks(guild: Guild, steve: int):
    assert ok(guild.get(ROLLBACK), 202)["status"] in ("queued", "computing")
    # Waits for the one that just started
    compute_server(guild)
    assert ok(guild.get(ROLLBACK))["players"] == 2


def test_the_hall_has_everyone_who_finished_theirs(guild: Guild, steve: int):
    for thorny_id in (steve, guild.owner):
        ok(guild.get(player_path(thorny_id)), 202)
        compute(guild, thorny_id)
    ok(guild.post(f"{player_path(steve)}/view", {"event": "completed"}))
    [entry] = ok(guild.get(ROLLBACK))["hall"]
    assert (entry["thorny_id"], entry["gamertag"]) == (steve, "Steve")
