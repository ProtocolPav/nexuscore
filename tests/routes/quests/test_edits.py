"""
Editing a quest while players are on it, for example to fix a mistake.

A changed target keeps its count, a new one starts at 0 and a removed one disappears. A new objective is added for
everyone still on the quest. Finished attempts stay as they were.
"""
import pytest

from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import EDITS_MISS_PLAYERS
from tests.helpers.quests import (
    PROGRESS,
    accept,
    active,
    all_progress,
    counted,
    edit,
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


@pytest.fixture
def player(guild: Guild) -> int:
    return guild.new_player()


@pytest.fixture
def witches(guild: Guild, player: int) -> dict:
    """A quest to kill 10 witches, which the player is on. They have killed 4."""
    quest = new_quest(guild, objective(kill("witch", 10)))
    progress = start(guild, accept(guild, player, quest))
    ok(save(guild, progress, counted(progress, 4)))
    return quest


def targets(guild: Guild, player: int, index: int = 0) -> list[tuple[str, str, int]]:
    """The id, type and count of the targets the player is working on."""
    return [
        (t["target_uuid"], t["target_type"], t["count"])
        for t in active(guild, player)["objectives"][index]["target_progress"]
    ]


def change_targets(guild: Guild, quest: dict, *new: dict, **fields) -> list[dict]:
    """Replaces the targets of the first objective, and returns the saved ones."""
    objective_id = quest["objectives"][0]["objective_id"]
    edited = ok(edit(guild, quest, {"objective_id": objective_id, "targets": list(new), **fields}))
    return edited["objectives"][0]["targets"]


def test_changing_a_targets_mob_keeps_the_count(guild: Guild, player: int, witches: dict):
    """What the site sends when you pick another mob on the same target."""
    [witch] = witches["objectives"][0]["targets"]
    [zombie] = change_targets(guild, witches, {**witch, "entity": "minecraft:zombie"})
    assert (zombie["entity"], zombie["target_uuid"]) == ("minecraft:zombie", witch["target_uuid"])
    assert targets(guild, player) == [(witch["target_uuid"], "kill", 4)]


@pytest.mark.parametrize("count", [20, 3], ids=["more", "less than already done"])
def test_changing_how_many_are_needed_keeps_the_count(guild: Guild, player: int, witches: dict, count: int):
    [witch] = witches["objectives"][0]["targets"]
    change_targets(guild, witches, {**witch, "count": count})
    assert targets(guild, player) == [(witch["target_uuid"], "kill", 4)]


@EDITS_MISS_PLAYERS
def test_a_replaced_target_starts_at_0(guild: Guild, player: int, witches: dict):
    [zombie] = change_targets(guild, witches, kill("zombie", 10))
    assert targets(guild, player) == [(zombie["target_uuid"], "kill", 0)]


@EDITS_MISS_PLAYERS
def test_an_added_target_starts_at_0(guild: Guild, player: int, witches: dict):
    [witch] = witches["objectives"][0]["targets"]
    first, second = change_targets(guild, witches, witch, kill("husk", 5))
    assert targets(guild, player) == [(first["target_uuid"], "kill", 4), (second["target_uuid"], "kill", 0)]


@EDITS_MISS_PLAYERS
def test_a_removed_target_disappears(guild: Guild, player: int):
    quest = new_quest(guild, objective(kill("witch"), kill("husk")))
    progress = start(guild, accept(guild, player, quest))
    ok(save(guild, progress, counted(progress, 4, 2)))
    witch, husk = quest["objectives"][0]["targets"]
    change_targets(guild, quest, husk)
    assert targets(guild, player) == [(husk["target_uuid"], "kill", 2)]


@EDITS_MISS_PLAYERS
def test_changing_kill_to_mine_starts_at_0(guild: Guild, player: int, witches: dict):
    [stone] = change_targets(guild, witches, mine("stone", 5), objective_type="mine")
    assert targets(guild, player) == [(stone["target_uuid"], "mine", 0)]


@EDITS_MISS_PLAYERS
def test_a_new_objective_is_added_for_players_on_the_quest(guild: Guild, player: int, witches: dict):
    added = ok(edit(guild, witches, objective(mine(), order=1)))["objectives"][1]
    objectives = active(guild, player)["objectives"]
    assert [(o["objective_id"], o["status"]) for o in objectives] == [
        (witches["objectives"][0]["objective_id"], "active"), (added["objective_id"], "pending"),
    ]
    assert [(t["target_uuid"], t["count"]) for t in objectives[1]["target_progress"]] == [
        (added["targets"][0]["target_uuid"], 0),
    ]


@EDITS_MISS_PLAYERS
def test_an_added_death_limit_is_counted(guild: Guild, player: int, witches: dict):
    objective_id = witches["objectives"][0]["objective_id"]
    ok(edit(guild, witches, {"objective_id": objective_id,
                             "customizations": {"maximum_deaths": {"deaths": 3, "fail": True}}}))
    [saved] = active(guild, player)["objectives"]
    assert saved["customization_progress"] == {"maximum_deaths": {"deaths": 0}}


def test_swapping_objectives_changes_their_order_for_players_too(guild: Guild, player: int):
    quest = new_quest(guild, objective(kill()), objective(mine(), order=1))
    accept(guild, player, quest)
    first, second = [o["objective_id"] for o in quest["objectives"]]
    ok(edit(guild, quest, {"objective_id": first, "order_index": 1}, {"objective_id": second, "order_index": 0}))
    assert [o["objective_id"] for o in active(guild, player)["objectives"]] == [second, first]


@pytest.mark.parametrize("change", [
    {"title": "Changed", "description": "Changed", "tags": ["changed"]},
    {"end_time": from_now(days=30)},
    {"quest_type": "weekly"},
], ids=["texts", "a later end", "type"])
def test_other_edits_dont_touch_progress(guild: Guild, player: int, witches: dict, change: dict):
    before = active(guild, player)
    objective_id = witches["objectives"][0]["objective_id"]
    ok(edit(guild, witches, {"objective_id": objective_id, "description": "Changed", "rewards": [nugs(5)]}, **change))
    assert active(guild, player) == before


def test_moving_the_start_to_the_future_keeps_players_on_the_quest(guild: Guild, player: int, witches: dict):
    before = active(guild, player)
    ok(edit(guild, witches, start_time=from_now(days=2)))
    assert active(guild, player) == before
    ok(save(guild, before, counted(before, 5)))
    # Nobody else can take it until then
    refused(guild.post(PROGRESS, {"thorny_id": guild.new_player(), "quest_id": witches["quest_id"]}), 400)


@pytest.mark.parametrize("status", ["completed", "failed", "abandoned"])
def test_finished_attempts_stay_as_they_were(guild: Guild, player: int, witches: dict, status: str):
    done = finish(guild, active(guild, player), status)
    change_targets(guild, witches, kill("zombie", 10))
    ok(edit(guild, witches, objective(mine(), order=1)))
    assert all_progress(guild, player) == [done]


def test_a_player_who_accepts_later_gets_the_edited_quest(guild: Guild, player: int, witches: dict):
    [zombie] = change_targets(guild, witches, kill("zombie", 10))
    ok(edit(guild, witches, objective(mine(), order=1)))
    late = guild.new_player()
    accept(guild, late, witches)
    assert targets(guild, late) == [(zombie["target_uuid"], "kill", 0)]
    assert len(active(guild, late)["objectives"]) == 2


@pytest.mark.parametrize("edit_quest", [
    pytest.param(lambda guild, quest, witch: change_targets(guild, quest, {**witch, "entity": "minecraft:zombie"}),
                 id="another mob"),
    pytest.param(lambda guild, quest, witch: change_targets(guild, quest, kill("zombie", 10)),
                 marks=EDITS_MISS_PLAYERS, id="another target"),
    pytest.param(lambda guild, quest, witch: change_targets(guild, quest, witch, kill("husk", 10)),
                 marks=EDITS_MISS_PLAYERS, id="one more target"),
    pytest.param(lambda guild, quest, witch: ok(edit(guild, quest, objective(kill("husk", 10), order=1))),
                 marks=EDITS_MISS_PLAYERS, id="one more objective"),
])
def test_an_edited_quest_can_still_be_finished(guild: Guild, player: int, witches: dict, edit_quest):
    """Plays the edited quest the way the game does: every target of every objective has to be reached."""
    edit_quest(guild, witches, witches["objectives"][0]["targets"][0])
    quest = ok(guild.get(f"/guilds/me/quests/{witches['quest_id']}"))

    for index, wanted in enumerate(quest["objectives"]):
        progress = active(guild, player)
        assert index < len(progress["objectives"]), "The player never gets this objective"
        # The game finds a target by its id, and can't finish the objective when one is missing
        assert [t["target_uuid"] for t in progress["objectives"][index]["target_progress"]] == [
            t["target_uuid"] for t in wanted["targets"]
        ]
        last = index == len(quest["objectives"]) - 1
        ok(save(guild, progress,
                {**counted(progress, *[t["count"] for t in wanted["targets"]], index=index), "status": "completed",
                 "end_time": from_now()},
                **({"status": "completed", "end_time": from_now()} if last else {})))

    [done] = all_progress(guild, player)
    assert (done["status"], set(statuses(done))) == ("completed", {"completed"})
