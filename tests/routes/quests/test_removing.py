"""
Removing an objective or a reward from a quest, also while players are on it. This isn't built yet.
Players on a removed objective move on to the next one, without its reward. It can be restored for 30 days.
"""
import httpx
import pytest

from src.models.auth import Scope
from tests.helpers.api import Guild, ok, refused, token
from tests.helpers.known_bugs import CANT_REMOVE
from tests.helpers.quests import (
    QUESTS,
    accept,
    active,
    all_progress,
    counted,
    finish,
    from_now,
    kill,
    mine,
    new_quest,
    nugs,
    objective,
    save,
    start,
    statuses,
)

pytestmark = CANT_REMOVE


def objective_path(quest: dict, index: int = 0) -> str:
    return f"{QUESTS}/{quest['quest_id']}/objectives/{quest['objectives'][index]['objective_id']}"


def reward_path(quest: dict, index: int = 0, reward: int = 0) -> str:
    return f"{objective_path(quest, index)}/rewards/{quest['objectives'][index]['rewards'][reward]['reward_id']}"


def remove(guild: Guild, path: str) -> None:
    ok(guild.delete(path), 204)


def restore(guild: Guild, path: str) -> httpx.Response:
    return guild.post(f"{path}/restore")


def saved(guild: Guild, quest: dict) -> dict:
    return ok(guild.get(f"{QUESTS}/{quest['quest_id']}"))


def ids(objectives: list[dict]) -> list[int]:
    return [o["objective_id"] for o in objectives]


@pytest.fixture
def quest(guild: Guild) -> dict:
    """Kill 10 zombies, then mine 10 stone, then kill 10 husks. Every objective gives two rewards."""
    return new_quest(guild, *[
        objective(target, order=order, rewards=[nugs(10), nugs(20)])
        for order, target in enumerate([kill("zombie"), mine("stone"), kill("husk")])
    ])


@pytest.fixture
def player(guild: Guild, quest: dict) -> int:
    """Has killed 4 zombies."""
    player = guild.new_player()
    progress = start(guild, accept(guild, player, quest))
    ok(save(guild, progress, counted(progress, 4)))
    return player


def go_to(guild: Guild, player: int, index: int) -> None:
    """Completes the objective before this one, and starts this one."""
    progress = active(guild, player)
    ok(save(guild, progress, {**counted(progress, 10, index=index - 1), "status": "completed", "end_time": from_now()}))
    start(guild, progress, index)


# ---------- The quest ----------

@pytest.mark.parametrize("index", [0, 1, 2], ids=["first", "middle", "last"])
def test_a_removed_objective_is_gone_from_the_quest(guild: Guild, quest: dict, index: int):
    remove(guild, objective_path(quest, index))

    left = [o for i, o in enumerate(quest["objectives"]) if i != index]
    assert ids(saved(guild, quest)["objectives"]) == ids(left)
    [listed] = ok(guild.get(QUESTS))
    assert ids(listed["objectives"]) == ids(left)


def test_a_removed_reward_is_gone_from_its_objective(guild: Guild, quest: dict):
    first, second = quest["objectives"][0]["rewards"]
    remove(guild, reward_path(quest))

    objectives = saved(guild, quest)["objectives"]
    assert objectives[0]["rewards"] == [second]
    assert objectives[1:] == quest["objectives"][1:]


def test_an_objective_can_lose_its_last_reward(guild: Guild, quest: dict):
    remove(guild, reward_path(quest, reward=0))
    remove(guild, reward_path(quest, reward=1))
    assert saved(guild, quest)["objectives"][0]["rewards"] == []


def test_the_only_objective_cant_be_removed(guild: Guild):
    quest = new_quest(guild, objective(kill()))
    refused(guild.delete(objective_path(quest)), 409)
    assert saved(guild, quest) == quest


def test_the_last_objective_that_is_left_cant_be_removed(guild: Guild, quest: dict):
    remove(guild, objective_path(quest, 0))
    remove(guild, objective_path(quest, 1))
    refused(guild.delete(objective_path(quest, 2)), 409)
    assert ids(saved(guild, quest)["objectives"]) == ids(quest["objectives"][2:])


# ---------- Players who are on it ----------

def test_players_on_a_removed_objective_move_on_to_the_next(guild: Guild, quest: dict, player: int):
    remove(guild, objective_path(quest, 0))

    progress = active(guild, player)
    assert (progress["status"], statuses(progress)) == ("active", ["active", "pending"])
    assert ids(progress["objectives"]) == ids(quest["objectives"][1:])
    assert progress["objectives"][0]["start_time"] is not None
    assert [t["count"] for t in progress["objectives"][0]["target_progress"]] == [0]


def test_a_player_who_moved_on_can_finish_the_quest(guild: Guild, quest: dict, player: int):
    remove(guild, objective_path(quest, 0))
    assert finish(guild, active(guild, player))["status"] == "completed"


def test_removing_an_objective_that_comes_later_doesnt_touch_the_current_one(guild: Guild, quest: dict, player: int):
    before = active(guild, player)
    remove(guild, objective_path(quest, 2))
    assert active(guild, player)["objectives"] == before["objectives"][:2]


def test_removing_an_objective_that_is_done_doesnt_touch_the_current_one(guild: Guild, quest: dict, player: int):
    go_to(guild, player, 1)
    before = active(guild, player)
    remove(guild, objective_path(quest, 0))
    assert active(guild, player)["objectives"][-2:] == before["objectives"][1:]


def test_removing_the_last_objective_completes_the_quest_for_players_on_it(guild: Guild, quest: dict, player: int):
    go_to(guild, player, 1)
    go_to(guild, player, 2)
    remove(guild, objective_path(quest, 2))

    assert active(guild, player) is None
    [progress] = all_progress(guild, player)
    assert progress["status"] == "completed"
    assert progress["end_time"] is not None


def test_a_player_who_hasnt_started_still_waits(guild: Guild, quest: dict):
    waiting = guild.new_player()
    accept(guild, waiting, quest)
    remove(guild, objective_path(quest, 0))

    progress = active(guild, waiting)
    assert (ids(progress["objectives"]), statuses(progress)) == (ids(quest["objectives"][1:]), ["pending", "pending"])


@pytest.mark.parametrize("status", ["completed", "failed", "abandoned"])
def test_finished_attempts_keep_a_removed_objective(guild: Guild, quest: dict, player: int, status: str):
    done = finish(guild, active(guild, player), status)
    remove(guild, objective_path(quest, 0))
    assert all_progress(guild, player) == [done]


def test_a_player_who_accepts_later_doesnt_get_a_removed_objective(guild: Guild, quest: dict):
    remove(guild, objective_path(quest, 1))
    late = accept(guild, guild.new_player(), quest)
    assert ids(late["objectives"]) == [quest["objectives"][0]["objective_id"], quest["objectives"][2]["objective_id"]]


def test_removing_a_reward_doesnt_touch_progress(guild: Guild, quest: dict, player: int):
    before = active(guild, player)
    remove(guild, reward_path(quest))
    assert active(guild, player) == before


# ---------- Restoring ----------

@pytest.mark.parametrize("path", [objective_path, reward_path], ids=["objective", "reward"])
def test_what_was_removed_can_be_restored(guild: Guild, quest: dict, path):
    remove(guild, path(quest))
    ok(restore(guild, path(quest)))
    assert saved(guild, quest)["objectives"] == quest["objectives"]


@pytest.mark.parametrize("path,table", [(objective_path, "objective"), (reward_path, "reward")],
                         ids=["objective", "reward"])
def test_it_cant_be_restored_after_30_days(guild: Guild, quest: dict, path, table: str):
    remove(guild, path(quest))
    guild.api.sql(f"UPDATE quests_v3.{table} SET deleted_at = now() - interval '31 days' "
                  "WHERE quest_id = $1 AND deleted_at IS NOT NULL", quest["quest_id"])
    refused(restore(guild, path(quest)), 410)


# ---------- What is refused ----------

# These send the wrong request first and check it last. A route that doesn't exist answers with a 404 too

@pytest.mark.parametrize("path,resource", [(objective_path, "objective"), (reward_path, "reward")],
                         ids=["objective", "reward"])
def test_removing_it_twice_is_not_found(guild: Guild, quest: dict, path, resource: str):
    remove(guild, path(quest))
    refused(guild.delete(path(quest)), 404, resource)


@pytest.mark.parametrize("path", [objective_path, reward_path], ids=["objective", "reward"])
def test_another_guild_cant_remove_it(guild: Guild, other_guild: Guild, quest: dict, path):
    response = other_guild.delete(path(quest))
    assert saved(guild, quest) == quest

    remove(guild, path(quest))
    refused(response, 404, "quest")


def test_an_objective_must_be_in_the_quest_and_a_reward_in_the_objective(guild: Guild, quest: dict):
    other = new_quest(guild, objective(kill()), objective(mine(), order=1))
    first = quest["objectives"][0]
    wrong_objective = guild.delete(f"{QUESTS}/{other['quest_id']}/objectives/{first['objective_id']}")
    wrong_reward = guild.delete(f"{objective_path(quest, 1)}/rewards/{first['rewards'][0]['reward_id']}")
    assert (saved(guild, quest), saved(guild, other)) == (quest, other)

    remove(guild, objective_path(other))
    refused(wrong_objective, 404, "objective")
    refused(wrong_reward, 404, "reward")


@pytest.mark.parametrize("path", [objective_path, reward_path], ids=["objective", "reward"])
def test_removing_needs_the_scope_to_write_quests(guild: Guild, quest: dict, path):
    read = token(guild.guild_id, [Scope.GUILDS_QUESTS_READ])
    refused(guild.api.request("DELETE", path(quest), headers=read), 403)
    assert saved(guild, quest) == quest
