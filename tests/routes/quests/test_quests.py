"""Creating, reading, editing and listing quests."""
from datetime import datetime

import pytest

from src.models.auth import Scope
from tests.helpers.api import Guild, ok, refused, token
from tests.helpers.known_bugs import BAD_QUESTS, CANT_CLEAR_FIELDS, OTHER_GUILDS_USERS, UNKNOWN_IDS, WRONG_INPUT
from tests.helpers.quests import (
    QUESTS,
    edit,
    ended_quest,
    from_now,
    item,
    kill,
    mine,
    new_quest,
    nugs,
    objective,
    quest_body,
    script_event,
    visit,
)


def saved_quests(guild: Guild) -> int:
    return len(guild.api.sql("SELECT 1 FROM quests_v3.quest WHERE guild_id = $1", guild.guild_id))


def everything(guild: Guild, quest: dict) -> dict:
    return ok(guild.get(f"{QUESTS}/{quest['quest_id']}"))


# ---------- Creating ----------

def test_a_new_quest_is_saved_as_sent(guild: Guild):
    body = quest_body(
        guild,
        objective(kill("witch", 3), kill("zombie", 5), order=0, rewards=[nugs(50), item("diamond", 2)], display="Hunt"),
        objective(mine("diamond_ore", 1), order=1),
        title="The Lantern Road", description="Follow the lanterns", tags=["story", "night"], quest_type="story",
    )
    created = ok(guild.post(QUESTS, body), 201)

    for field in ("title", "description", "tags", "quest_type"):
        assert created[field] == body[field]
    for field in ("start_time", "end_time"):
        assert datetime.fromisoformat(created[field]) == datetime.fromisoformat(body[field])
    assert created["created_by"]["thorny_id"] == guild.owner
    assert created["last_edited_at"] is None

    first, second = created["objectives"]
    assert (first["description"], first["display"], first["logic"]) == ("Objective 0", "Hunt", "and")
    assert [(t["entity"], t["count"]) for t in first["targets"]] == [("minecraft:witch", 3), ("minecraft:zombie", 5)]
    assert [(r["balance"], r["item"], r["count"]) for r in first["rewards"]] == [
        (50, None, None), (None, "minecraft:diamond", 2),
    ]
    assert (second["objective_type"], second["rewards"]) == ("mine", [])

    assert everything(guild, created) == created


@pytest.mark.parametrize("quest_type", ["minor", "side", "story", "weekly"])
def test_every_quest_type_can_be_created(guild: Guild, quest_type: str):
    assert new_quest(guild, quest_type=quest_type)["quest_type"] == quest_type


@pytest.mark.parametrize("target,expected", [
    (kill("ender_dragon", 1), {"entity": "minecraft:ender_dragon", "count": 1}),
    (mine("oak_log", 64), {"block": "minecraft:oak_log", "count": 64}),
    (mine("*_ore", 5), {"block": "minecraft:*_ore"}),
    (script_event("everthorn:bell", 3), {"script_id": "everthorn:bell", "count": 3}),
    (visit(), {"coordinates": [10, 64, -20], "horizontal_radius": 5, "vertical_radius": 3, "seconds": 4}),
    (visit(vertical_radius=None), {"vertical_radius": None}),
], ids=["kill", "mine", "mine anything that matches", "scriptevent", "visit", "visit at any height"])
def test_every_target_type_keeps_its_details(guild: Guild, target: dict, expected: dict):
    [saved] = new_quest(guild, objective(target))["objectives"][0]["targets"]
    assert {field: saved[field] for field in expected} == expected
    assert saved["target_uuid"]


@pytest.mark.parametrize("customizations", [
    {"mainhand": {"item": "minecraft:iron_sword"}},
    {"location": {"coordinates": [0, 70, 0], "horizontal_radius": 20, "vertical_radius": 10}},
    {"timer": {"seconds": 300, "fail": True}},
    {"timer": {"seconds": 300, "fail": False}},
    {"maximum_deaths": {"deaths": 2, "fail": True}},
    {"natural_block": {}},
    {"waypoint": {"waypoints": [
        {"coordinates": [1, 2, 3], "waypoint_type": "star", "dimension": "minecraft:nether"},
        {"coordinates": [4, 5, 6], "waypoint_type": "question", "dimension": "minecraft:overworld"},
    ]}},
], ids=["mainhand", "location", "timer that fails", "timer that skips", "maximum deaths", "natural block", "waypoints"])
def test_every_customization_is_kept(guild: Guild, customizations: dict):
    quest = new_quest(guild, objective(mine(), customizations=customizations))
    saved = quest["objectives"][0]["customizations"]
    assert {name: value for name, value in saved.items() if value is not None} == customizations


@pytest.mark.parametrize("metadata", [
    {"metadata_type": "enchantment", "enchantment_id": "minecraft:sharpness", "enchantment_level": 5},
    {"metadata_type": "enchantment_random", "level_min": 10, "level_max": 30, "treasure": True},
    {"metadata_type": "potion", "potion_effect": "minecraft:healing", "potion_delivery": "splash"},
    {"metadata_type": "name", "item_name": "Lantern Keeper"},
    {"metadata_type": "lore", "item_lore": ["It glows", "A little"]},
    {"metadata_type": "damage", "damage_percentage": 12.5},
], ids=lambda value: value["metadata_type"])
def test_every_kind_of_item_metadata_is_kept(guild: Guild, metadata: dict):
    quest = new_quest(guild, objective(rewards=[item("iron_sword", 1, item_metadata=[metadata], display_name="A sword")]))
    [reward] = quest["objectives"][0]["rewards"]
    assert (reward["item_metadata"], reward["display_name"]) == ([metadata], "A sword")


def test_or_logic_keeps_its_total(guild: Guild):
    quest = new_quest(guild, objective(kill("cow"), kill("pig"), logic="or", target_count=12))
    assert (quest["objectives"][0]["logic"], quest["objectives"][0]["target_count"]) == ("or", 12)


def test_objectives_come_back_in_order(guild: Guild):
    quest = new_quest(guild, objective(order=2), objective(order=0), objective(order=1))
    assert [o["order_index"] for o in quest["objectives"]] == [0, 1, 2]


@pytest.mark.parametrize("fields", [
    pytest.param({"end_time": from_now(days=-3)}, marks=BAD_QUESTS, id="ends before it starts"),
    pytest.param({"objectives": []}, marks=BAD_QUESTS, id="no objectives"),
    pytest.param({"objectives": [objective(order=0), objective(order=0)]}, marks=BAD_QUESTS, id="same position twice"),
    pytest.param({"title": ""}, marks=BAD_QUESTS, id="empty title"),
    pytest.param({"title": "   "}, marks=BAD_QUESTS, id="title of only spaces"),
    pytest.param({"title": "a" * 81}, marks=BAD_QUESTS, id="title of 81 characters"),
    pytest.param({"start_time": from_now(days=-9), "end_time": from_now(days=-5)}, marks=BAD_QUESTS,
                 id="over already"),
    pytest.param({"quest_type": "daily"}, id="daily quests can't be made by hand"),
    pytest.param({"quest_type": "epic"}, id="unknown quest type"),
    pytest.param({"start_time": "tomorrow"}, id="start isn't a time"),
    pytest.param({"tags": None}, id="no tags"),
    pytest.param({"created_by": None}, id="no creator"),
])
def test_a_bad_quest_is_refused(guild: Guild, fields: dict):
    refused(guild.post(QUESTS, quest_body(guild, **fields)), 422)
    assert saved_quests(guild) == 0


@pytest.mark.parametrize("bad", [
    pytest.param({"targets": []}, id="no targets"),
    pytest.param({"targets": [kill(), mine()]}, id="mixed target types"),
    pytest.param({"objective_type": "mine"}, id="targets of another type than the objective"),
    pytest.param({"targets": [kill(count=0)]}, id="0 to kill"),
    pytest.param({"targets": [kill(count=-1)]}, id="-1 to kill"),
    pytest.param({"targets": [kill("not an id!")]}, id="not a Minecraft id"),
    pytest.param({"objective_type": "deliver"}, id="unknown objective type"),
    pytest.param({"logic": "xor"}, id="unknown logic"),
    pytest.param({"logic": "or"}, marks=BAD_QUESTS, id="any of these without a total"),
    pytest.param({"logic": "or", "target_count": 0}, marks=BAD_QUESTS, id="any of these with a total of 0"),
    pytest.param({"rewards": [nugs(-50)]}, marks=BAD_QUESTS, id="negative nugs"),
    pytest.param({"rewards": [item(count=0)]}, marks=BAD_QUESTS, id="0 items"),
    pytest.param({"rewards": [item(count=-1)]}, marks=BAD_QUESTS, id="-1 items"),
    pytest.param({"rewards": [{**nugs(), "balance": None}]}, id="empty reward"),
    pytest.param({"rewards": [{**item(), "balance": 5}]}, id="nugs and an item in one reward"),
    pytest.param({"rewards": [{**item(), "count": None}]}, id="item without a count"),
    pytest.param({"rewards": [item(item_metadata=[{"metadata_type": "glow"}])]}, id="unknown item metadata"),
    pytest.param({"customizations": {"timer": {"fail": True}}}, id="timer without a time"),
    pytest.param({"customizations": {"timer": {"seconds": 0, "fail": True}}}, marks=BAD_QUESTS, id="timer of 0"),
    pytest.param({"customizations": {"timer": {"seconds": -5, "fail": True}}}, marks=BAD_QUESTS, id="timer below 0"),
    pytest.param({"customizations": {"maximum_deaths": {"deaths": 0, "fail": True}}}, marks=BAD_QUESTS,
                 id="0 deaths allowed"),
    pytest.param({"customizations": {"maximum_deaths": {"deaths": -1, "fail": True}}}, marks=BAD_QUESTS,
                 id="-1 deaths allowed"),
])
def test_a_bad_objective_is_refused(guild: Guild, bad: dict):
    refused(guild.post(QUESTS, quest_body(guild, {**objective(), **bad})), 422)
    assert saved_quests(guild) == 0


@pytest.mark.parametrize("field", ["start_time", "end_time", "title", "description", "tags", "quest_type",
                                   "created_by", "objectives"])
def test_every_field_is_needed(guild: Guild, field: str):
    body = quest_body(guild)
    del body[field]
    [error] = refused(guild.post(QUESTS, body), 422)
    assert error["loc"] == ["body", field]


@UNKNOWN_IDS
def test_the_creator_must_exist(guild: Guild):
    refused(guild.post(QUESTS, quest_body(guild, created_by=2_000_000_000)), 400)


@OTHER_GUILDS_USERS
def test_the_creator_must_be_in_the_guild(guild: Guild, other_guild: Guild):
    refused(guild.post(QUESTS, quest_body(guild, created_by=other_guild.owner)), 400)
    assert saved_quests(guild) == 0


# ---------- Reading ----------

def test_an_unknown_quest_is_not_found(guild: Guild):
    refused(guild.get(f"{QUESTS}/2000000000"), 404, "quest")
    refused(edit(guild, {"quest_id": 2_000_000_000}, title="Changed"), 404, "quest")


def test_another_guilds_quest_is_not_found(guild: Guild, other_guild: Guild):
    quest = new_quest(other_guild)
    refused(guild.get(f"{QUESTS}/{quest['quest_id']}"), 404, "quest")
    refused(edit(guild, quest, title="Changed"), 404, "quest")
    assert everything(other_guild, quest) == quest


def test_reading_and_writing_need_their_own_scope(guild: Guild):
    read, write = token(guild.guild_id, [Scope.GUILDS_QUESTS_READ]), token(guild.guild_id, [Scope.GUILDS_QUESTS_WRITE])
    body = quest_body(guild)

    ok(guild.api.request("GET", QUESTS, headers=read))
    assert refused(guild.api.request("POST", QUESTS, headers=read, json=body), 403)["scope"] == "guilds.quests:write"
    ok(guild.api.request("POST", QUESTS, headers=write, json=body), 201)
    assert refused(guild.api.request("GET", QUESTS, headers=write), 403)["scope"] == "guilds.quests:read"


# ---------- Editing ----------

def test_an_edit_only_changes_what_is_sent(guild: Guild):
    quest = new_quest(guild, objective(rewards=[nugs(10)]))
    edited = ok(edit(guild, quest, title="Changed"))

    assert edited["title"] == "Changed"
    assert edited["last_edited_at"] is not None
    assert {**edited, "title": quest["title"], "last_edited_at": None} == quest
    assert everything(guild, quest) == edited


@pytest.mark.parametrize("field,value", [
    ("title", "Changed"),
    ("description", "Changed"),
    ("tags", ["changed"]),
    ("tags", []),
    ("quest_type", "weekly"),
])
def test_every_text_of_a_quest_can_be_edited(guild: Guild, field: str, value):
    quest = new_quest(guild)
    ok(edit(guild, quest, **{field: value}))
    assert everything(guild, quest)[field] == value


def test_the_creator_and_dates_can_be_edited(guild: Guild):
    quest, player = new_quest(guild), guild.new_player()
    start, stop = from_now(days=1), from_now(days=2)
    edited = ok(edit(guild, quest, created_by=player, start_time=start, end_time=stop))
    assert edited["created_by"]["thorny_id"] == player
    assert datetime.fromisoformat(edited["start_time"]) == datetime.fromisoformat(start)
    assert datetime.fromisoformat(edited["end_time"]) == datetime.fromisoformat(stop)


def test_a_quest_can_be_ended_early(guild: Guild):
    """A new quest can't be over already, but an edit may put its end in the past."""
    quest = new_quest(guild)
    ok(edit(guild, quest, end_time=from_now(minutes=-1)))
    assert names(guild, active=True) == []
    assert names(guild, past=True) == [quest["title"]]


def test_a_title_can_have_80_characters(guild: Guild):
    quest = new_quest(guild, title="a" * 80)
    assert ok(edit(guild, quest, title="b" * 80))["title"] == "b" * 80


def test_put_works_the_same_as_patch(guild: Guild):
    quest = new_quest(guild)
    edited = ok(guild.request("PUT", f"{QUESTS}/{quest['quest_id']}", json={"title": "Changed"}))
    assert (edited["title"], edited["objectives"]) == ("Changed", quest["objectives"])


@pytest.mark.parametrize("field,value", [
    ("description", "Changed"),
    ("display", "Changed"),
    ("order_index", 5),
    ("logic", "sequential"),
    ("target_count", 7),
])
def test_every_field_of_an_objective_can_be_edited(guild: Guild, field: str, value):
    quest = new_quest(guild, objective(), objective(order=1))
    second = quest["objectives"][1]
    edited = ok(edit(guild, quest, {"objective_id": second["objective_id"], field: value}))
    assert edited["objectives"] == [quest["objectives"][0], {**second, field: value}]


def test_objectives_and_rewards_can_be_added(guild: Guild):
    quest = new_quest(guild, objective(rewards=[nugs(10)]))
    [first] = quest["objectives"]
    edited = ok(edit(guild, quest,
                     {"objective_id": first["objective_id"], "rewards": [item("diamond", 3)]},
                     objective(mine(), order=1, rewards=[nugs(20)])))

    assert [(r["balance"], r["item"]) for r in edited["objectives"][0]["rewards"]] == [
        (10, None), (None, "minecraft:diamond"),
    ]
    assert edited["objectives"][1]["objective_type"] == "mine"
    assert [r["balance"] for r in edited["objectives"][1]["rewards"]] == [20]


def test_a_reward_can_be_edited(guild: Guild):
    quest = new_quest(guild, objective(rewards=[nugs(10), item("diamond", 1)]))
    [first] = quest["objectives"]
    money, diamond = first["rewards"]
    edited = ok(edit(guild, quest, {"objective_id": first["objective_id"], "rewards": [
        {"reward_id": money["reward_id"], "balance": 25},
        {"reward_id": diamond["reward_id"], "count": 4, "display_name": "Shiny"},
    ]}))
    assert edited["objectives"][0]["rewards"] == [
        {**money, "balance": 25}, {**diamond, "count": 4, "display_name": "Shiny"},
    ]


@CANT_CLEAR_FIELDS
def test_the_display_text_of_an_objective_can_be_removed(guild: Guild):
    quest = new_quest(guild, objective(display="Custom"))
    [first] = quest["objectives"]
    edited = ok(edit(guild, quest, {"objective_id": first["objective_id"], "display": None}))
    assert edited["objectives"][0]["display"] is None


@CANT_CLEAR_FIELDS
def test_a_reward_can_change_from_nugs_to_an_item(guild: Guild):
    quest = new_quest(guild, objective(rewards=[nugs(10)]))
    [first] = quest["objectives"]
    edited = ok(edit(guild, quest, {"objective_id": first["objective_id"], "rewards": [
        {"reward_id": first["rewards"][0]["reward_id"], **item("diamond", 3)},
    ]}))
    [reward] = edited["objectives"][0]["rewards"]
    assert (reward["balance"], reward["item"], reward["count"]) == (None, "minecraft:diamond", 3)


@BAD_QUESTS
@pytest.mark.parametrize("fields", [
    pytest.param({"end_time": from_now(days=-10)}, id="ends before it starts"),
    pytest.param({"start_time": from_now(days=30)}, id="starts after it ends"),
    pytest.param({"title": ""}, id="empty title"),
    pytest.param({"title": "a" * 81}, id="title of 81 characters"),
    pytest.param({"objectives": None}, id="objectives are null"),
    pytest.param({"objectives": [{"description": "Only a description"}]}, id="half-filled new objective"),
    pytest.param({"objectives": [objective(order=0)]}, id="new objective in a position that is taken"),
])
def test_a_bad_edit_of_a_quest_is_refused(guild: Guild, fields: dict):
    quest = new_quest(guild)
    response = guild.patch(f"{QUESTS}/{quest['quest_id']}", fields)
    assert response.status_code in (400, 422), f"{response.status_code}: {response.text}"
    assert everything(guild, quest) == quest


@BAD_QUESTS
@pytest.mark.parametrize("fields", [
    pytest.param({"targets": []}, id="no targets"),
    pytest.param({"targets": [kill(count=0)]}, id="0 to kill"),
    pytest.param({"targets": [mine()]}, id="targets of another type than the objective"),
    pytest.param({"objective_type": "mine"}, id="another type than its targets"),
    pytest.param({"logic": "or"}, id="any of these without a total"),
    pytest.param({"customizations": {"timer": {"seconds": 0, "fail": True}}}, id="timer of 0"),
    pytest.param({"customizations": {"maximum_deaths": {"deaths": 0, "fail": True}}}, id="0 deaths allowed"),
    pytest.param({"rewards": [nugs(-50)]}, id="new reward with negative nugs"),
    pytest.param({"rewards": [item(count=0)]}, id="new reward of 0 items"),
    pytest.param({"rewards": [{"display_name": "Nothing"}]}, id="new reward without nugs or an item"),
])
def test_a_bad_edit_of_an_objective_is_refused(guild: Guild, fields: dict):
    quest = new_quest(guild)
    response = edit(guild, quest, {"objective_id": quest["objectives"][0]["objective_id"], **fields})
    assert response.status_code in (400, 422), f"{response.status_code}: {response.text}"
    assert everything(guild, quest) == quest


@pytest.mark.parametrize("objectives", [
    [{"objective_id": 2_000_000_000, "description": "Changed"}],
    [{"description": "Changed", "rewards": [{"reward_id": 2_000_000_000, "balance": 5}]}],
], ids=["objective", "reward"])
def test_an_unknown_objective_or_reward_saves_nothing(guild: Guild, objectives: list[dict]):
    quest = new_quest(guild)
    objectives = [{"objective_id": quest["objectives"][0]["objective_id"], **o} for o in objectives]
    refused(edit(guild, quest, *objectives, title="Changed"), 404)
    assert everything(guild, quest) == quest


@UNKNOWN_IDS
def test_an_edit_cant_set_an_unknown_creator(guild: Guild):
    quest = new_quest(guild)
    refused(edit(guild, quest, created_by=2_000_000_000), 400)


# ---------- Lists ----------

@pytest.fixture
def quests(guild: Guild) -> dict[str, int]:
    """One quest for every time, by name."""
    second = guild.new_player()
    return {name: (ended_quest if name == "past" else new_quest)(guild, title=name, **fields)["quest_id"]
            for name, fields in {
        "past": {"start_time": from_now(days=-20), "end_time": from_now(days=-10), "quest_type": "story"},
        "running": {"start_time": from_now(days=-5), "end_time": from_now(days=5), "quest_type": "side"},
        "long": {"start_time": from_now(days=-30), "end_time": from_now(days=60), "quest_type": "story",
                 "created_by": second},
        "future": {"start_time": from_now(days=10), "end_time": from_now(days=20), "quest_type": "weekly"},
    }.items()}


def names(guild: Guild, **filters) -> list[str]:
    return [quest["title"] for quest in ok(guild.get(QUESTS, **filters))]


def test_the_newest_quest_comes_first(guild: Guild, quests: dict[str, int]):
    assert names(guild) == ["future", "long", "running", "past"]


def test_a_new_guild_has_no_quests(guild: Guild):
    assert names(guild) == []


def test_a_list_only_has_the_guilds_own_quests(guild: Guild, other_guild: Guild, quests: dict[str, int]):
    new_quest(other_guild, title="other")
    assert "other" not in names(guild)
    assert names(other_guild) == ["other"]


@pytest.mark.parametrize("filters,expected", [
    ({"active": True}, ["long", "running"]),
    ({"future": True}, ["future"]),
    ({"past": True}, ["past"]),
    ({"active": False}, ["future", "long", "running", "past"]),
    ({"quest_types": ["story"]}, ["long", "past"]),
    ({"quest_types": ["side", "weekly"]}, ["future", "running"]),
    ({"exclude_quest_types": ["story"]}, ["future", "running"]),
    ({"quest_types": ["story", "side"], "exclude_quest_types": ["side"]}, ["long", "past"]),
    ({"active": True, "quest_types": ["story"]}, ["long"]),
    ({"time_start": from_now(days=-25)}, ["future", "running", "past"]),
    ({"time_end": from_now(days=6)}, ["running", "past"]),
    ({"time_start": from_now(days=-25), "time_end": from_now(days=6)}, ["running", "past"]),
    ({"quest_types": ["epic"]}, []),
], ids=str)
def test_filters(guild: Guild, quests: dict[str, int], filters: dict, expected: list[str]):
    assert names(guild, **filters) == expected


def test_quests_can_be_filtered_by_creator(guild: Guild, quests: dict[str, int]):
    long = ok(guild.get(f"{QUESTS}/{quests['long']}"))
    second = long["created_by"]["thorny_id"]
    assert names(guild, creator_thorny_ids=[second]) == ["long"]
    assert names(guild, creator_thorny_ids=[guild.owner]) == ["future", "running", "past"]
    assert len(names(guild, creator_thorny_ids=[guild.owner, second])) == 4


def test_pages_dont_overlap(guild: Guild, quests: dict[str, int]):
    assert names(guild, page=1, page_size=3) == ["future", "long", "running"]
    assert names(guild, page=2, page_size=3) == ["past"]
    assert names(guild, page=3, page_size=3) == []


@WRONG_INPUT
@pytest.mark.parametrize("page", [{"page": 0}, {"page": -1}, {"page_size": 0}, {"page_size": -1}], ids=str)
def test_a_page_below_1_is_refused(guild: Guild, page: dict):
    refused(guild.get(QUESTS, **page), 422)


def test_a_quest_is_active_until_the_moment_it_ends(guild: Guild):
    new_quest(guild, title="ending", start_time=from_now(days=-1), end_time=from_now(seconds=30))
    ended_quest(guild, title="ended", start_time=from_now(days=-1), end_time=from_now(seconds=-1))
    assert names(guild, active=True) == ["ending"]
    assert names(guild, past=True) == ["ended"]
