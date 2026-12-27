"""Rolling a daily quest from a template, and which templates are allowed. Needs no database."""
import random
from collections import Counter
from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.models.quests.daily import DailyTemplateDB, DailyTemplateIn, RandomCount
from src.services.daily_quest import DailyQuestService
from src.utils.daily_generator import daily_window, generate_daily_quest
from tests.helpers.dailies import between, one_of, template_body
from tests.helpers.quests import kill, mine, script_event, visit

DAY = date(2026, 3, 10)
ROLLS = 200


def template(**fields) -> DailyTemplateIn:
    return DailyTemplateIn(**template_body(1, **fields))


def rolls(**fields) -> list:
    """Many quests from the same template. The seed makes every run the same."""
    rng, rolled = random.Random(1), template(**fields)
    return [generate_daily_quest(rolled, DAY, rng) for _ in range(ROLLS)]


def objectives(**fields) -> list:
    return [quest.objectives[0] for quest in rolls(**fields)]


# ---------- Dates ----------

@pytest.mark.parametrize("hours", [24, 30, 48])
def test_a_daily_starts_at_midnight_utc(hours: int):
    start, end = daily_window(DAY, hours)
    assert start == datetime(2026, 3, 10, tzinfo=timezone.utc)
    assert end - start == timedelta(hours=hours)


def test_dailies_overlap_when_they_are_longer_than_a_day():
    _, first_end = daily_window(DAY, 30)
    second_start, _ = daily_window(DAY + timedelta(days=1), 30)
    assert first_end - second_start == timedelta(hours=6)


def test_dailies_of_24_hours_dont_overlap():
    assert daily_window(DAY, 24)[1] == daily_window(DAY + timedelta(days=1), 24)[0]


# ---------- Rolling ----------

def test_a_rolled_quest():
    quest = generate_daily_quest(template(), DAY, duration_hours=30)
    assert (quest.quest_type, quest.tags, quest.created_by) == ("daily", ["daily"], 1)
    assert (quest.start_time, quest.end_time) == daily_window(DAY, 30)
    assert (quest.title, quest.description) == ("Daily: Shear Pressure", "Kill 5 Sheep!")
    [objective] = quest.objectives
    assert (objective.description, objective.display, objective.order_index) == ("Kill 5 Sheep", None, 0)
    assert [(t.entity, t.count) for t in objective.targets] == [("minecraft:sheep", 5)]
    assert [r.balance for r in objective.rewards] == [10]


def test_a_count_uses_the_whole_range():
    counts = {o.targets[0].count for o in objectives(targets=[kill("sheep", between(5, 8))])}
    assert counts == {5, 6, 7, 8}


def test_a_count_only_uses_the_choices():
    counts = {o.targets[0].count for o in objectives(targets=[kill("sheep", one_of(5, 10, 20))])}
    assert counts == {5, 10, 20}


def test_all_targets_are_used_by_default():
    targets = [kill(name, one_of(1)) for name in ("cow", "pig", "sheep")]
    assert {len(o.targets) for o in objectives(targets=targets)} == {3}


def test_target_picks_choose_different_targets():
    targets = [kill(name, one_of(1)) for name in ("cow", "pig", "sheep")]
    rolled = objectives(targets=targets, target_picks=between(1, 2))
    assert {len(o.targets) for o in rolled} == {1, 2}
    assert {t.entity for o in rolled for t in o.targets} == {"minecraft:cow", "minecraft:pig", "minecraft:sheep"}
    assert all(len({t.entity for t in o.targets}) == len(o.targets) for o in rolled)


def test_more_picks_than_targets_uses_all_of_them():
    [objective, *_] = objectives(target_picks=one_of(5))
    assert len(objective.targets) == 1


def test_every_roll_has_its_own_target_ids():
    ids = [o.targets[0].target_uuid for o in objectives()]
    assert len(set(ids)) == ROLLS


@pytest.mark.parametrize("fields,text", [
    ({"targets": [kill("cow", one_of(3))]}, "3 Cow"),
    ({"targets": [kill("cow", one_of(3)), kill("pig", one_of(2))]}, "3 Cow and 2 Pig"),
    ({"targets": [kill("cow", one_of(3)), kill("pig", one_of(2)), kill("cave_spider", one_of(1))]},
     "3 Cow, 2 Pig and 1 Cave Spider"),
    ({"targets": [kill("cow", one_of(3)), kill("pig", one_of(2))], "logic": "or", "target_count": one_of(9)},
     "9 Cow or Pig"),
    ({"targets": [mine("diamond_ore", one_of(4))], "objective_type": "mine"}, "4 Diamond Ore"),
    ({"targets": [script_event("everthorn:ring_bell", one_of(1))], "objective_type": "scriptevent"}, "1 Ring Bell"),
    ({"targets": [visit(count=one_of(1))], "objective_type": "visit"}, "1 the harbour"),
], ids=["one", "two", "three", "or", "mine", "scriptevent", "visit"])
def test_targets_are_written_out(fields: dict, text: str):
    assert generate_daily_quest(template(description="{targets}", **fields), DAY).description == text


def test_placeholders_work_in_every_text():
    texts = dict.fromkeys(("title", "description", "objective_description", "objective_display"), "{count}: {targets}")
    quest = generate_daily_quest(template(**texts), DAY)
    [objective] = quest.objectives
    assert {quest.title, quest.description, objective.description, objective.display} == {"5: 5 Sheep"}


def test_an_unknown_placeholder_is_left_as_it_is():
    assert generate_daily_quest(template(title="Hi {name}"), DAY).title == "Hi {name}"


def test_the_count_is_the_sum_of_all_targets():
    targets = [kill("cow", one_of(3)), kill("pig", one_of(2))]
    assert generate_daily_quest(template(title="{count}", targets=targets), DAY).title == "5"


# ---------- Rewards and customizations ----------

def test_reward_picks_choose_different_rewards():
    rewards = [{"balance": between(5, 6)}, {"item": "minecraft:diamond", "count": one_of(1, 2)},
               {"item": "minecraft:bread", "count": one_of(8), "display_name": "Fresh bread"}]
    rolled = [o.rewards for o in objectives(rewards=rewards, reward_picks=2)]
    assert {len(r) for r in rolled} == {2}
    seen = {(r.item, r.balance, r.count, r.display_name) for rewards in rolled for r in rewards}
    assert seen == {
        (None, 5, None, None), (None, 6, None, None),
        ("minecraft:diamond", None, 1, None), ("minecraft:diamond", None, 2, None),
        ("minecraft:bread", None, 8, "Fresh bread"),
    }


@pytest.mark.parametrize("fields", [{"reward_picks": 0}, {"rewards": []}], ids=["no picks", "no rewards"])
def test_a_daily_can_give_nothing(fields: dict):
    assert all(o.rewards == [] for o in objectives(**fields))


def test_more_reward_picks_than_rewards_gives_all_of_them():
    assert {len(o.rewards) for o in objectives(reward_picks=5)} == {1}


@pytest.mark.parametrize("name,option,expected", [
    ("mainhand", {"items": ["minecraft:bow"]}, {"item": "minecraft:bow"}),
    ("timer", {"seconds": one_of(60), "fail": False}, {"seconds": 60, "fail": False}),
    ("maximum_deaths", {"deaths": one_of(0)}, {"deaths": 0, "fail": True}),
])
def test_a_customization_is_added_by_chance(name: str, option: dict, expected: dict):
    def added(chance: float) -> list[dict]:
        rolled = objectives(customizations={name: {**option, "chance": chance}})
        return [value.model_dump() for o in rolled if (value := getattr(o.customizations, name)) is not None]

    assert added(0) == []
    assert added(1) == [expected] * ROLLS
    assert 0 < len(added(0.5)) < ROLLS


def test_a_natural_block_can_be_needed_for_mining():
    [objective, *_] = objectives(targets=[mine(count=one_of(1))], objective_type="mine",
                                 customizations={"natural_block": {"chance": 1}})
    assert objective.customizations.natural_block is not None


@pytest.mark.parametrize("show_waypoint", [True, False])
def test_a_location_can_come_with_a_waypoint(show_waypoint: bool):
    places = [{"coordinates": [x, 64, 0], "horizontal_radius": 5, "vertical_radius": 5} for x in (1, 2)]
    rolled = [o.customizations for o in objectives(customizations={
        "location": {"chance": 1, "locations": places, "show_waypoint": show_waypoint},
    })]
    assert {c.location.coordinates[0] for c in rolled} == {1, 2}
    if show_waypoint:
        assert all([w.coordinates for w in c.waypoint.waypoints] == [c.location.coordinates] for c in rolled)
    else:
        assert all(c.waypoint is None for c in rolled)


# ---------- Choosing a template ----------

def pool(*weights: int) -> list[DailyTemplateDB]:
    return [
        DailyTemplateDB(**template_body(1, weight=weight), template_id=index, guild_id=1, created_at=datetime.now())
        for index, weight in enumerate(weights, start=1)
    ]


def chosen(templates: list[DailyTemplateDB], previous: int | None) -> Counter:
    rng = random.Random(1)
    return Counter(DailyQuestService._choose_template(templates, previous, rng).template_id for _ in range(1000))


def test_yesterdays_template_is_not_repeated():
    assert set(chosen(pool(1, 1, 1), previous=2)) == {1, 3}


def test_the_only_template_can_be_repeated():
    assert chosen(pool(1), previous=1) == {1: 1000}


def test_a_heavier_template_is_chosen_more_often():
    counts = chosen(pool(1, 9), previous=None)
    assert 50 < counts[1] < 150


# ---------- Templates that make no sense ----------

@pytest.mark.parametrize("fields", [
    {}, {"min": 1}, {"max": 1}, {"min": 5, "max": 4}, {"min": -1, "max": 4}, {"choices": []}, {"choices": [1, -1]},
    {"choices": [1], "min": 1, "max": 2},
], ids=str)
def test_a_bad_random_count_is_refused(fields: dict):
    with pytest.raises(ValidationError):
        RandomCount(**fields)


@pytest.mark.parametrize("fields", [
    pytest.param({"targets": []}, id="no targets"),
    pytest.param({"targets": [mine(count=one_of(1))]}, id="targets of another type"),
    pytest.param({"targets": [kill(count=between(0, 5))]}, id="can roll 0 to kill"),
    pytest.param({"logic": "or"}, id="any of these without a total"),
    pytest.param({"logic": "or", "target_count": one_of(0, 5)}, id="any of these can roll 0"),
    pytest.param({"target_picks": one_of(0, 1)}, id="can pick no targets"),
    pytest.param({"weight": 0}, id="weight 0"),
    pytest.param({"reward_picks": -1}, id="negative reward picks"),
    pytest.param({"rewards": [{}]}, id="empty reward"),
    pytest.param({"rewards": [{"balance": one_of(1), "item": "minecraft:dirt", "count": one_of(1)}]},
                 id="nugs and an item in one reward"),
    pytest.param({"rewards": [{"item": "minecraft:dirt"}]}, id="item without a count"),
    pytest.param({"rewards": [{"item": "minecraft:dirt", "count": between(0, 2)}]}, id="can roll 0 items"),
    pytest.param({"customizations": {"timer": {"chance": 1.5, "seconds": one_of(5)}}}, id="chance above 1"),
    pytest.param({"customizations": {"mainhand": {"chance": 1, "items": []}}}, id="mainhand without items"),
    pytest.param({"customizations": {"natural_block": {"chance": 1}}}, id="natural block on a kill objective"),
    pytest.param({"objective_type": "visit", "targets": [visit(count=one_of(1))],
                  "customizations": {"mainhand": {"chance": 1, "items": ["minecraft:bow"]}}},
                 id="mainhand on a visit objective"),
    pytest.param({"objective_type": "visit", "targets": [visit(count=one_of(1))],
                  "customizations": {"location": {"chance": 1, "locations": [
                      {"coordinates": [0, 0, 0], "horizontal_radius": 1, "vertical_radius": 1}]}}},
                 id="location on a visit objective"),
])
def test_a_bad_template_is_refused(fields: dict):
    with pytest.raises(ValidationError):
        template(**fields)
