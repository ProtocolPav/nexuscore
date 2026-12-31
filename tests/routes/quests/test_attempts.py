"""What players do with quests: accepting, playing, finishing, dropping and running out of time."""
import pytest

from src.dependencies.database import db
from src.dependencies.services import build_quest_progress_service
from src.models.auth import Scope
from tests.helpers.api import Guild, ok, refused, token
from tests.helpers.known_bugs import IMPOSSIBLE_PROGRESS, OTHER_GUILDS_PROGRESS, OTHER_GUILDS_USERS, UNKNOWN_IDS
from tests.helpers.quests import (
    PROGRESS,
    accept,
    active,
    all_progress,
    counted,
    edit,
    end,
    ended_quest,
    finish,
    from_now,
    kill,
    mine,
    new_quest,
    objective,
    reached,
    save,
    script_event,
    start,
    statuses,
    visit,
)

FINISHED = ["completed", "failed", "abandoned"]


@pytest.fixture
def player(guild: Guild) -> int:
    return guild.new_player()


@pytest.fixture
def quest(guild: Guild) -> dict:
    return new_quest(guild, objective(kill(count=3)), objective(mine(count=2), order=1))


def current(guild: Guild, progress: dict) -> dict:
    """What is saved about a progress now."""
    [found] = [p for p in all_progress(guild, progress["thorny_id"]) if p["progress_id"] == progress["progress_id"]]
    return found


def run_out_of_time(guild: Guild) -> int:
    """What the background loop does every minute."""
    return guild.api.run(build_quest_progress_service(db).abandon_expired())


# ---------- Accepting ----------

def test_an_accepted_quest_is_waiting_to_be_started(guild: Guild, player: int, quest: dict):
    progress = accept(guild, player, quest)
    assert (progress["thorny_id"], progress["quest_id"]) == (player, quest["quest_id"])
    assert (progress["status"], progress["start_time"], progress["end_time"]) == ("active", None, None)
    assert progress["accept_time"]

    assert [o["objective_id"] for o in progress["objectives"]] == [o["objective_id"] for o in quest["objectives"]]
    for saved, original in zip(progress["objectives"], quest["objectives"]):
        assert (saved["status"], saved["start_time"], saved["end_time"]) == ("pending", None, None)
        assert [(t["target_uuid"], t["target_type"], t["count"]) for t in saved["target_progress"]] == [
            (t["target_uuid"], t["target_type"], 0) for t in original["targets"]
        ]

    assert active(guild, player) == progress
    assert all_progress(guild, player) == [progress]


@pytest.mark.parametrize("target", [kill(), mine(), script_event(), visit()], ids=lambda t: t["target_type"])
def test_every_target_type_starts_at_0(guild: Guild, player: int, target: dict):
    progress = accept(guild, player, new_quest(guild, objective(target)))
    [saved] = progress["objectives"][0]["target_progress"]
    assert (saved["target_type"], saved["count"]) == (target["target_type"], 0)
    if target["target_type"] == "visit":
        assert saved["seconds"] == 0


def test_deaths_are_only_counted_when_the_objective_limits_them(guild: Guild, player: int):
    limited = {"maximum_deaths": {"deaths": 2, "fail": True}, "timer": {"seconds": 60, "fail": True}}
    progress = accept(guild, player, new_quest(guild, objective(customizations=limited), objective(order=1)))
    assert [o["customization_progress"] for o in progress["objectives"]] == [
        {"maximum_deaths": {"deaths": 0}}, {"maximum_deaths": None},
    ]


@pytest.mark.parametrize("make_quest", [
    lambda guild: new_quest(guild, start_time=from_now(hours=1)),
    lambda guild: ended_quest(guild, start_time=from_now(days=-5), end_time=from_now(hours=-1)),
], ids=["not started yet", "already over"])
def test_a_quest_can_only_be_accepted_while_it_runs(guild: Guild, player: int, make_quest):
    quest = make_quest(guild)
    refused(guild.post(PROGRESS, {"thorny_id": player, "quest_id": quest["quest_id"]}), 400)
    assert all_progress(guild, player) == []


def test_a_quest_that_doesnt_exist_cant_be_accepted(guild: Guild, player: int):
    refused(guild.post(PROGRESS, {"thorny_id": player, "quest_id": 2_000_000_000}), 404, "quest")


def test_another_guilds_quest_cant_be_accepted(guild: Guild, other_guild: Guild, player: int):
    quest = new_quest(other_guild)
    refused(guild.post(PROGRESS, {"thorny_id": player, "quest_id": quest["quest_id"]}), 404, "quest")
    assert all_progress(guild, player) == []


@UNKNOWN_IDS
def test_an_unknown_player_cant_accept_a_quest(guild: Guild, quest: dict):
    refused(guild.post(PROGRESS, {"thorny_id": 2_000_000_000, "quest_id": quest["quest_id"]}), 400)


@OTHER_GUILDS_USERS
def test_a_player_of_another_guild_cant_accept_a_quest(guild: Guild, other_guild: Guild, quest: dict):
    refused(guild.post(PROGRESS, {"thorny_id": other_guild.owner, "quest_id": quest["quest_id"]}), 400)


@pytest.mark.parametrize("body", [{}, {"thorny_id": 1}, {"quest_id": 1}, {"thorny_id": "me", "quest_id": 1}], ids=str)
def test_accepting_needs_a_player_and_a_quest(guild: Guild, body: dict):
    refused(guild.post(PROGRESS, body), 422)


def test_accepting_and_reading_need_their_own_scope(guild: Guild, player: int, quest: dict):
    read, write = token(guild.guild_id, [Scope.GUILDS_QUESTS_READ]), token(guild.guild_id, [Scope.GUILDS_QUESTS_WRITE])
    body = {"thorny_id": player, "quest_id": quest["quest_id"]}
    refused(guild.api.request("POST", PROGRESS, headers=read, json=body), 403)
    refused(guild.api.request("GET", f"{PROGRESS}/user/{player}", headers=write), 403)
    ok(guild.api.request("POST", PROGRESS, headers=write, json=body), 201)
    assert len(ok(guild.api.request("GET", f"{PROGRESS}/user/{player}", headers=read))) == 1


# ---------- Several quests, and several attempts. Thorny only offers one at a time, the API allows more ----------

def test_the_quest_accepted_first_is_the_active_one(guild: Guild, player: int, quest: dict):
    second_quest = new_quest(guild)
    first, second = accept(guild, player, quest), accept(guild, player, second_quest)
    assert active(guild, player) == first

    finish(guild, first)
    assert active(guild, player) == second

    finish(guild, second)
    assert active(guild, player) is None


def test_finishing_the_later_quest_keeps_the_first_active(guild: Guild, player: int, quest: dict):
    first, second = accept(guild, player, quest), accept(guild, player, new_quest(guild))
    finish(guild, second)
    assert active(guild, player) == first


def test_playing_one_quest_leaves_the_other_alone(guild: Guild, player: int, quest: dict):
    first, second = accept(guild, player, quest), accept(guild, player, quest)
    start(guild, first)
    ok(save(guild, first, counted(first, 2)))
    assert current(guild, second) == second


def test_the_same_quest_can_be_accepted_twice_at_once(guild: Guild, player: int, quest: dict):
    first, second = accept(guild, player, quest), accept(guild, player, quest)
    assert first["progress_id"] != second["progress_id"]
    assert active(guild, player) == first
    finish(guild, first)
    assert active(guild, player) == second


@pytest.mark.parametrize("status", FINISHED)
def test_a_finished_quest_can_be_tried_again(guild: Guild, player: int, quest: dict, status: str):
    first = finish(guild, accept(guild, player, quest), status)
    second = accept(guild, player, quest)

    assert (second["status"], statuses(second)) == ("active", ["pending", "pending"])
    assert [t["count"] for o in second["objectives"] for t in o["target_progress"]] == [0, 0]
    assert active(guild, player) == second
    # The first attempt is still there, as it ended
    assert current(guild, first) == first
    assert len(all_progress(guild, player)) == 2


def test_dropping_a_quest_only_drops_the_active_one(guild: Guild, player: int, quest: dict):
    first, second = accept(guild, player, quest), accept(guild, player, new_quest(guild))
    ok(guild.delete(f"{PROGRESS}/user/{player}/active"), 204)
    assert current(guild, first)["status"] == "abandoned"
    assert active(guild, player) == second


def test_players_dont_share_progress(guild: Guild, player: int, quest: dict):
    other = guild.new_player()
    mine_, theirs = accept(guild, player, quest), accept(guild, other, quest)
    finish(guild, mine_)
    assert active(guild, other) == theirs
    assert all_progress(guild, other) == [theirs]


# ---------- Playing, as the game saves it ----------

def test_playing_a_quest_from_start_to_finish(guild: Guild, player: int, quest: dict):
    progress = accept(guild, player, quest)
    first, second = progress["objectives"]

    started = start(guild, progress)
    assert (started["status"], statuses(started)) == ("active", ["active", "pending"])
    assert started["start_time"] == started["objectives"][0]["start_time"] is not None

    ok(save(guild, progress, {**counted(progress, 2), "status": "active"}))
    assert active(guild, player)["objectives"][0]["target_progress"][0]["count"] == 2

    # The first objective is done, so the game starts the second in the same save
    moved_on = ok(save(guild, progress,
                       {**counted(progress, 3), "status": "completed", "end_time": from_now()},
                       {"objective_id": second["objective_id"], "status": "active", "start_time": from_now()}))
    assert (moved_on["status"], statuses(moved_on)) == ("active", ["completed", "active"])
    assert moved_on["start_time"] == started["start_time"]

    done = ok(save(guild, progress,
                   {**counted(progress, 2, index=1), "status": "completed", "end_time": from_now()},
                   status="completed", end_time=from_now()))
    assert (done["status"], statuses(done)) == ("completed", ["completed", "completed"])
    assert done["end_time"] is not None
    assert [t["count"] for o in done["objectives"] for t in o["target_progress"]] == [3, 2]
    assert active(guild, player) is None
    assert all_progress(guild, player) == [done]


def test_a_save_only_changes_what_is_sent(guild: Guild, player: int, quest: dict):
    progress = start(guild, accept(guild, player, quest))
    saved = ok(save(guild, progress, counted(progress, 1)))
    expected = [dict(o) for o in progress["objectives"]]
    expected[0]["target_progress"] = [{**expected[0]["target_progress"][0], "count": 1}]
    assert saved == {**progress, "objectives": expected}
    assert ok(save(guild, progress)) == saved


def test_seconds_and_deaths_are_saved(guild: Guild, player: int):
    limited = objective(visit(), customizations={"maximum_deaths": {"deaths": 3, "fail": True}})
    progress = start(guild, accept(guild, player, new_quest(guild, limited)))
    [target] = progress["objectives"][0]["target_progress"]
    ok(save(guild, progress, {
        "objective_id": progress["objectives"][0]["objective_id"],
        "target_progress": [{**target, "seconds": 3}],
        "customization_progress": {"maximum_deaths": {"deaths": 2}},
    }))
    [saved] = active(guild, player)["objectives"]
    assert saved["target_progress"][0]["seconds"] == 3
    assert saved["customization_progress"] == {"maximum_deaths": {"deaths": 2}}


def test_a_skipped_objective_can_be_failed_in_a_completed_quest(guild: Guild, player: int, quest: dict):
    """A timer that doesn't fail the quest makes the game skip the objective."""
    progress = start(guild, accept(guild, player, quest))
    first, second = progress["objectives"]
    ok(save(guild, progress,
            {"objective_id": first["objective_id"], "status": "failed", "end_time": from_now()},
            {"objective_id": second["objective_id"], "status": "active", "start_time": from_now()}))
    done = ok(save(guild, progress, {**counted(progress, 2, index=1), "status": "completed", "end_time": from_now()},
                   status="completed", end_time=from_now()))
    assert (done["status"], statuses(done)) == ("completed", ["failed", "completed"])


def test_failing_a_quest(guild: Guild, player: int, quest: dict):
    failed = finish(guild, start(guild, accept(guild, player, quest)), "failed")
    assert (failed["status"], statuses(failed)) == ("failed", ["failed", "failed"])
    assert active(guild, player) is None


def test_patch_works_the_same_as_put(guild: Guild, player: int, quest: dict):
    progress = accept(guild, player, quest)
    first = progress["objectives"][0]["objective_id"]
    body = {"objectives": [{"objective_id": first, "status": "active", "start_time": from_now()}]}
    assert statuses(ok(guild.patch(f"{PROGRESS}/{progress['progress_id']}", body))) == ["active", "pending"]


# ---------- After the end ----------

@pytest.mark.parametrize("status", FINISHED)
def test_nothing_changes_after_a_quest_is_finished(guild: Guild, player: int, quest: dict, status: str):
    done = finish(guild, accept(guild, player, quest), status)
    for fields in ({"status": "active"}, {"status": "completed"}, {}):
        detail = refused(save(guild, done, counted(done, 1), **fields), 409)
        # The game stops retrying when it gets exactly this
        assert (detail["error"], detail["status"]) == ("progress_finished", status)
    assert current(guild, done) == done


# ---------- Impossible progress ----------

@pytest.mark.parametrize("target_progress", [
    pytest.param([{"count": -5}], marks=IMPOSSIBLE_PROGRESS, id="negative count"),
    pytest.param([{"target_type": "mine"}], marks=IMPOSSIBLE_PROGRESS, id="mining on a kill objective"),
    pytest.param([{"target_uuid": "123e4567-e89b-42d3-a456-426655440000"}], marks=IMPOSSIBLE_PROGRESS,
                 id="unknown target"),
    pytest.param([], marks=IMPOSSIBLE_PROGRESS, id="no targets"),
    pytest.param([{"count": "many"}], id="count isn't a number"),
    pytest.param([{"target_type": "swim"}], id="unknown target type"),
])
def test_impossible_target_progress_is_refused(guild: Guild, player: int, quest: dict, target_progress: list[dict]):
    progress = start(guild, accept(guild, player, quest))
    first = progress["objectives"][0]
    response = save(guild, progress, {
        "objective_id": first["objective_id"],
        "target_progress": [{**first["target_progress"][0], **changes} for changes in target_progress],
    })
    assert response.status_code in (400, 422), f"{response.status_code}: {response.text}"
    assert current(guild, progress) == progress


@IMPOSSIBLE_PROGRESS
@pytest.mark.parametrize("changes", [
    pytest.param({"customization_progress": {"maximum_deaths": {"deaths": -1}}}, id="negative deaths"),
    pytest.param({"start_time": from_now(), "end_time": from_now(hours=-1)}, id="ends before it starts"),
])
def test_an_impossible_objective_is_refused(guild: Guild, player: int, changes: dict):
    limited = objective(customizations={"maximum_deaths": {"deaths": 3, "fail": True}})
    progress = start(guild, accept(guild, player, new_quest(guild, limited)))
    response = save(guild, progress, {"objective_id": progress["objectives"][0]["objective_id"], **changes})
    assert response.status_code in (400, 422), f"{response.status_code}: {response.text}"
    assert current(guild, progress) == progress


@IMPOSSIBLE_PROGRESS
@pytest.mark.parametrize("first,second", [("pending", "pending"), ("completed", "pending"), ("completed", "active")])
def test_a_quest_cant_be_completed_with_open_objectives(guild: Guild, player: int, quest: dict, first: str, second: str):
    progress = accept(guild, player, quest)
    objectives = [
        {**(count if status == "completed" else {"objective_id": count["objective_id"]}), "status": status}
        for count, status in zip(reached(guild, progress), (first, second))
    ]
    response = save(guild, progress, *objectives, status="completed", end_time=from_now())
    assert response.status_code in (400, 422), f"{response.status_code}: {response.text}"
    assert current(guild, progress) == progress


@IMPOSSIBLE_PROGRESS
@pytest.mark.parametrize("body", [{"objectives": None}, {"objectives": [{"status": "active"}]}],
                         ids=["objectives are null", "objective without an id"])
def test_a_broken_save_is_refused(guild: Guild, player: int, quest: dict, body: dict):
    progress = accept(guild, player, quest)
    response = guild.request("PUT", f"{PROGRESS}/{progress['progress_id']}", json=body)
    assert response.status_code in (400, 422), f"{response.status_code}: {response.text}"


def test_an_unknown_status_is_refused(guild: Guild, player: int, quest: dict):
    progress = accept(guild, player, quest)
    refused(save(guild, progress, status="won"), 422)
    refused(save(guild, progress, {"objective_id": progress["objectives"][0]["objective_id"], "status": "won"}), 422)
    assert current(guild, progress) == progress


def test_an_objective_of_another_quest_saves_nothing(guild: Guild, player: int, quest: dict):
    progress, other = accept(guild, player, quest), accept(guild, player, new_quest(guild))
    mine_, theirs = progress["objectives"][0]["objective_id"], other["objectives"][0]["objective_id"]
    refused(save(guild, progress, {"objective_id": mine_, "status": "active"},
                 {"objective_id": theirs, "status": "active"}), 404, "objective progress")
    assert current(guild, progress) == progress
    assert current(guild, other) == other


def test_unknown_progress_is_not_found(guild: Guild, player: int):
    refused(save(guild, {"progress_id": 2_000_000_000}), 404, "quest progress")


# ---------- Reaching the number an objective asks for ----------

def count(guild: Guild, progress: dict, index: int = 0) -> list[int]:
    return [target["count"] for target in current(guild, progress)["objectives"][index]["target_progress"]]


def completed(progress: dict, *counts: int) -> dict:
    """The first objective, completed with this many of each target."""
    return {**counted(progress, *counts), "status": "completed", "end_time": from_now()}


@IMPOSSIBLE_PROGRESS
def test_more_than_needed_is_saved_as_what_is_needed(guild: Guild, player: int, quest: dict):
    """Without an error, because the game sends a refused save again and again."""
    progress = start(guild, accept(guild, player, quest))
    ok(save(guild, progress, counted(progress, 25)))
    assert count(guild, progress) == [3]


def test_any_of_these_counts_past_the_number_of_one_target(guild: Guild, player: int):
    """10 zombies or husks in any mix, so 7 zombies is fine although the zombie target itself says 1."""
    mix = objective(kill("zombie", 1), kill("husk", 1), logic="or", target_count=10)
    progress = start(guild, accept(guild, player, new_quest(guild, mix, objective(order=1))))
    ok(save(guild, progress, completed(progress, 7, 3)))
    assert count(guild, progress) == [7, 3]


def test_an_objective_can_be_completed_after_its_number_was_lowered(guild: Guild, player: int):
    """The player has 8 of 10 when an admin lowers it to 5. The next kill then completes it."""
    quest = new_quest(guild, objective(kill(count=10)), objective(order=1))
    progress = start(guild, accept(guild, player, quest))
    ok(save(guild, progress, counted(progress, 8)))
    [first, _] = quest["objectives"]
    ok(edit(guild, quest, {"objective_id": first["objective_id"], "targets": [{**first["targets"][0], "count": 5}]}))
    assert statuses(ok(save(guild, progress, completed(progress, 9)))) == ["completed", "pending"]


@IMPOSSIBLE_PROGRESS
@pytest.mark.parametrize("asked,counts", [
    pytest.param(objective(kill(count=10)), [3], id="3 of 10"),
    pytest.param(objective(kill("zombie", 2), kill("husk", 2)), [2, 0], id="one of two targets"),
    pytest.param(objective(kill("zombie", 1), kill("husk", 1), logic="or", target_count=10), [6, 3],
                 id="9 of any 10"),
    pytest.param(objective(kill("zombie", 2), kill("husk", 2), logic="sequential"), [2, 1],
                 id="halfway through the last of a sequence"),
])
def test_an_objective_cant_be_completed_too_early(guild: Guild, player: int, asked: dict, counts: list[int]):
    progress = start(guild, accept(guild, player, new_quest(guild, asked, objective(order=1))))
    response = save(guild, progress, completed(progress, *counts))
    assert response.status_code in (400, 409, 422), f"{response.status_code}: {response.text}"
    assert current(guild, progress) == progress


@IMPOSSIBLE_PROGRESS
@pytest.mark.parametrize("at_once", [True, False], ids=["in one save", "one after the other"])
def test_two_objectives_cant_be_active(guild: Guild, player: int, quest: dict, at_once: bool):
    progress = accept(guild, player, quest)
    first, second = [
        {"objective_id": o["objective_id"], "status": "active", "start_time": from_now()} for o in progress["objectives"]
    ]
    if not at_once:
        progress = ok(save(guild, progress, first))
    response = save(guild, progress, *([first, second] if at_once else [second]))
    assert response.status_code in (400, 409, 422), f"{response.status_code}: {response.text}"
    assert current(guild, progress) == progress


# ---------- Corrections. The site marks what an admin changes, and only that can take progress away ----------

def correct(guild: Guild, progress: dict, *objectives: dict, **fields):
    """What the site sends when an admin edits a player's progress."""
    return guild.patch(f"{PROGRESS}/{progress['progress_id']}",
                       {"objectives": list(objectives), "correction": True, **fields})


@IMPOSSIBLE_PROGRESS
def test_the_game_cant_lower_a_count(guild: Guild, player: int, quest: dict):
    progress = start(guild, accept(guild, player, quest))
    ok(save(guild, progress, counted(progress, 2)))
    response = save(guild, progress, counted(progress, 1))
    assert response.status_code in (400, 409, 422), f"{response.status_code}: {response.text}"
    assert count(guild, progress) == [2]


def test_the_same_count_can_be_saved_again(guild: Guild, player: int, quest: dict):
    progress = start(guild, accept(guild, player, quest))
    for _ in range(2):
        ok(save(guild, progress, counted(progress, 2)))
    assert count(guild, progress) == [2]


def test_an_admin_can_lower_a_count(guild: Guild, player: int, quest: dict):
    progress = start(guild, accept(guild, player, quest))
    ok(save(guild, progress, counted(progress, 2)))
    ok(correct(guild, progress, counted(progress, 1)))
    assert count(guild, progress) == [1]
    # The game continues from there
    ok(save(guild, progress, counted(progress, 2)))
    assert count(guild, progress) == [2]


def test_an_admin_can_put_a_player_back_an_objective(guild: Guild, player: int, quest: dict):
    progress = start(guild, accept(guild, player, quest))
    second = {"objective_id": progress["objectives"][1]["objective_id"]}
    ok(save(guild, progress, completed(progress, 3), {**second, "status": "active", "start_time": from_now()}))
    ok(correct(guild, progress, {**counted(progress, 0), "status": "active"}, {**second, "status": "pending"}))
    assert statuses(current(guild, progress)) == ["active", "pending"]
    assert count(guild, progress) == [0]


@IMPOSSIBLE_PROGRESS
def test_a_correction_cant_be_impossible_either(guild: Guild, player: int, quest: dict):
    progress = start(guild, accept(guild, player, quest))
    second = {"objective_id": progress["objectives"][1]["objective_id"], "status": "active", "start_time": from_now()}
    for response in (correct(guild, progress, second), correct(guild, progress, counted(progress, -1))):
        assert response.status_code in (400, 409, 422), f"{response.status_code}: {response.text}"
    assert current(guild, progress) == progress


# ---------- Dropping ----------

def test_dropping_a_quest_keeps_what_was_done(guild: Guild, player: int):
    quest = new_quest(guild, objective(), objective(order=1), objective(order=2))
    progress = accept(guild, player, quest)
    ok(save(guild, progress,
            {**reached(guild, progress)[0], "status": "completed",
             "start_time": from_now(minutes=-2), "end_time": from_now(minutes=-1)},
            {"objective_id": progress["objectives"][1]["objective_id"], "status": "active", "start_time": from_now()}))

    ok(guild.delete(f"{PROGRESS}/user/{player}/active"), 204)
    [dropped] = all_progress(guild, player)
    assert (dropped["status"], statuses(dropped)) == ("abandoned", ["completed", "abandoned", "pending"])
    assert dropped["end_time"] is not None
    assert dropped["objectives"][1]["end_time"] is not None
    assert dropped["objectives"][2]["end_time"] is None


def test_a_quest_can_be_dropped_before_it_starts(guild: Guild, player: int, quest: dict):
    accept(guild, player, quest)
    ok(guild.delete(f"{PROGRESS}/user/{player}/active"), 204)
    [dropped] = all_progress(guild, player)
    assert (dropped["status"], statuses(dropped)) == ("abandoned", ["pending", "pending"])


def test_without_a_quest_there_is_nothing_to_show_or_drop(guild: Guild, player: int, quest: dict):
    refused(guild.get(f"{PROGRESS}/user/{player}/active"), 404, "quest progress")
    refused(guild.delete(f"{PROGRESS}/user/{player}/active"), 404, "quest progress")
    assert all_progress(guild, player) == []

    finish(guild, accept(guild, player, quest))
    refused(guild.delete(f"{PROGRESS}/user/{player}/active"), 404, "quest progress")


# ---------- Running out of time ----------

def test_a_quest_that_ends_is_abandoned(guild: Guild, player: int, quest: dict):
    playing, waiting = start(guild, accept(guild, player, quest)), accept(guild, guild.new_player(), quest)
    done = finish(guild, accept(guild, guild.new_player(), quest))
    other = accept(guild, player, new_quest(guild))
    end(guild, quest)

    assert run_out_of_time(guild) == 2
    expired = current(guild, playing)
    assert (expired["status"], statuses(expired)) == ("abandoned", ["abandoned", "pending"])
    assert expired["end_time"] == expired["objectives"][0]["end_time"] is not None
    assert (current(guild, waiting)["status"], statuses(current(guild, waiting))) == (
        "abandoned", ["pending", "pending"],
    )
    # Finished attempts and other quests stay as they were
    assert current(guild, done) == done
    assert active(guild, player) == other

    assert run_out_of_time(guild) == 0
    assert current(guild, playing) == expired


def test_the_game_is_told_when_a_quest_ran_out_of_time(guild: Guild, player: int, quest: dict):
    progress = start(guild, accept(guild, player, quest))
    end(guild, quest)
    run_out_of_time(guild)
    assert refused(save(guild, progress, counted(progress, 3)), 409)["status"] == "abandoned"


def test_a_quest_can_be_finished_just_after_it_ends(guild: Guild, player: int, quest: dict):
    """Until the background loop runs, which is every minute."""
    progress = start(guild, accept(guild, player, quest))
    end(guild, quest)
    assert finish(guild, progress)["status"] == "completed"
    assert run_out_of_time(guild) == 0
    assert current(guild, progress)["status"] == "completed"


def test_extending_an_ended_quest_brings_nobody_back(guild: Guild, player: int, quest: dict):
    """Thorny only offers quests a player never accepted, so whoever was on it can't take it again."""
    progress = start(guild, accept(guild, player, quest))
    end(guild, quest)
    run_out_of_time(guild)
    abandoned = current(guild, progress)
    ok(edit(guild, quest, end_time=from_now(days=3)))
    assert active(guild, player) is None
    assert all_progress(guild, player) == [abandoned]
    # Someone new can still take it
    accept(guild, guild.new_player(), quest)


# ---------- Guilds ----------

@OTHER_GUILDS_PROGRESS
@pytest.mark.parametrize("method,path", [
    ("GET", "user/{thorny_id}"),
    ("GET", "user/{thorny_id}/active"),
    ("DELETE", "user/{thorny_id}/active"),
    ("PATCH", "{progress_id}"),
], ids=["all progress", "active quest", "dropping", "saving"])
def test_another_guilds_progress_cant_be_seen_or_changed(guild: Guild, other_guild: Guild, player: int, quest: dict,
                                                         method: str, path: str):
    progress = accept(guild, player, quest)
    body = {"status": "failed"} if method == "PATCH" else None
    refused(other_guild.request(method, f"{PROGRESS}/{path.format(**progress)}", json=body), 404)
    assert current(guild, progress) == progress
