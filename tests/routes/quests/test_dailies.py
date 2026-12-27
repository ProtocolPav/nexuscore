"""Daily templates, generating dailies, and players accepting them."""
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import pytest

from src.dependencies.database import db
from src.dependencies.services import build_daily_quest_service, build_quest_progress_service
from src.settings import settings
from tests.helpers.api import Guild, ok, refused
from tests.helpers.dailies import DAILY, TEMPLATES, new_template, one_of, template_body
from tests.helpers.known_bugs import (
    BAD_QUESTS,
    DAILY_ACCEPTED_TWICE,
    DAILY_PLACEHOLDERS,
    OTHER_GUILDS_USERS,
    REPLACED_DAILY_IS_LISTED,
    UNKNOWN_IDS,
)
from tests.helpers.quests import (
    PROGRESS,
    QUESTS,
    accept,
    active,
    all_progress,
    edit,
    finish,
    kill,
    mine,
    new_quest,
    start,
    statuses,
)

# What makes a template crash when a quest is written from it
BROKEN_TEXTS = ["{", "}", "{0}", "{count:z}", "{targets.name}"]


@pytest.fixture
def player(guild: Guild) -> int:
    return guild.new_player()


@pytest.fixture(autouse=True)
def only_this_tests_templates(api) -> Iterator[None]:
    """The background loop looks at every guild, so a template left behind would be used in the next test."""
    yield
    api.sql("DELETE FROM quests_v3.daily_template")


def today(days: int = 0) -> date:
    return datetime.now(timezone.utc).date() + timedelta(days=days)


def generate(guild: Guild, days: int = 0, **params) -> dict:
    return ok(guild.post(f"{DAILY}/generate", quest_date=today(days).isoformat(), **params))


def accept_daily(guild: Guild, thorny_id: int) -> dict:
    return ok(guild.post(f"{PROGRESS}/user/{thorny_id}/daily"))


def make_yesterdays(guild: Guild, quest: dict, ends_in: timedelta) -> None:
    """Moves today's daily to yesterday, as if a night had passed."""
    guild.api.sql("UPDATE quests_v3.daily_quest SET quest_date = $2 WHERE quest_id = $1", quest["quest_id"], today(-1))
    guild.api.sql("""
        UPDATE quests_v3.quest SET start_time = start_time - interval '1 day', end_time = now() + $2::interval
        WHERE quest_id = $1
    """, quest["quest_id"], ends_in)


def fill_backlog(guild: Guild, days: int) -> None:
    """What the background loop does every minute."""
    guild.api.run(build_daily_quest_service(db).ensure_upcoming_quests(days))


# ---------- Templates ----------

def test_a_new_template_is_saved_as_sent(guild: Guild):
    body = template_body(
        guild.owner, enabled=False, weight=3, objective_display="{count} Sheep", logic="or", target_count=one_of(9),
        targets=[kill("sheep", one_of(5)), kill("cow", {"min": 1, "max": 4})], target_picks=one_of(2), reward_picks=2,
        customizations={"timer": {"chance": 0.5, "seconds": one_of(60, 90), "fail": False}},
        rewards=[{"balance": one_of(10)}, {"item": "minecraft:bread", "count": one_of(3), "display_name": "Bread"}],
    )
    created = ok(guild.post(TEMPLATES, body), 201)

    for field in ("name", "enabled", "weight", "created_by", "title", "description", "objective_description",
                  "objective_display", "objective_type", "logic", "reward_picks"):
        assert created[field] == body[field]
    assert [(t["entity"], t["count"]["choices"], t["count"]["max"]) for t in created["targets"]] == [
        ("minecraft:sheep", [5], None), ("minecraft:cow", None, 4),
    ]
    assert (created["target_count"]["choices"], created["target_picks"]["choices"]) == ([9], [2])
    timer = created["customizations"]["timer"]
    assert (timer["chance"], timer["seconds"]["choices"], timer["fail"]) == (0.5, [60, 90], False)
    assert [r["item"] for r in created["rewards"]] == [None, "minecraft:bread"]
    assert created["guild_id"] == guild.guild_id

    read = ok(guild.get(f"{TEMPLATES}/{created['template_id']}"))
    for template in (read, created):
        for target in template["targets"]:
            target.pop("target_uuid")
    assert read == created


def test_a_bad_template_is_refused(guild: Guild):
    refused(guild.post(TEMPLATES, template_body(guild.owner, targets=[mine(count=one_of(1))])), 422)
    assert ok(guild.get(TEMPLATES)) == []


def test_the_creator_of_a_template_must_be_in_the_guild(guild: Guild, other_guild: Guild):
    for creator in (2_000_000_000, other_guild.owner):
        refused(guild.post(TEMPLATES, template_body(creator)), 400)
        refused(guild.patch(f"{TEMPLATES}/{new_template(guild)['template_id']}", {"created_by": creator}), 400)


def test_templates_can_be_filtered(guild: Guild):
    new_template(guild, name="On")
    new_template(guild, name="Off", enabled=False)
    assert [t["name"] for t in ok(guild.get(TEMPLATES))] == ["On", "Off"]
    assert [t["name"] for t in ok(guild.get(TEMPLATES, enabled=True))] == ["On"]
    assert [t["name"] for t in ok(guild.get(TEMPLATES, enabled=False))] == ["Off"]


def test_an_edit_of_a_template_only_changes_what_is_sent(guild: Guild):
    template = new_template(guild, weight=2)
    edited = ok(guild.patch(f"{TEMPLATES}/{template['template_id']}", {"name": "Changed", "enabled": False}))
    assert (edited["name"], edited["enabled"], edited["weight"]) == ("Changed", False, 2)
    assert (edited["title"], edited["rewards"]) == (template["title"], template["rewards"])


@pytest.mark.parametrize("fields", [
    {"objective_type": "mine"}, {"logic": "or"}, {"targets": []}, {"targets": [mine(count=one_of(1))]},
], ids=str)
def test_an_edit_cant_break_a_template(guild: Guild, fields: dict):
    template = new_template(guild)
    refused(guild.patch(f"{TEMPLATES}/{template['template_id']}", fields), 400)
    assert ok(guild.get(f"{TEMPLATES}/{template['template_id']}"))["objective_type"] == "kill"


def test_another_guilds_template_is_not_found(guild: Guild, other_guild: Guild):
    path = f"{TEMPLATES}/{new_template(other_guild)['template_id']}"
    refused(guild.get(path), 404, "daily template")
    refused(guild.patch(path, {"name": "Changed"}), 404, "daily template")
    refused(guild.delete(path), 404, "daily template")
    assert ok(guild.get(TEMPLATES)) == []
    assert ok(other_guild.get(path))["name"] == "Sheep Hunt"


def test_deleting_a_template_keeps_its_quests(guild: Guild):
    template = new_template(guild)
    quest = generate(guild)
    ok(guild.delete(f"{TEMPLATES}/{template['template_id']}"), 204)
    refused(guild.get(f"{TEMPLATES}/{template['template_id']}"), 404, "daily template")
    [upcoming] = ok(guild.get(f"{DAILY}/upcoming"))
    assert (upcoming["template_id"], upcoming["quest"]) == (None, quest)


def test_a_preview_saves_nothing(guild: Guild):
    preview = ok(guild.post(f"{TEMPLATES}/preview", template_body(guild.owner)))
    assert (preview["title"], preview["quest_type"]) == ("Daily: Shear Pressure", "daily")
    assert ok(guild.get(TEMPLATES)) == ok(guild.get(QUESTS)) == []


@DAILY_PLACEHOLDERS
@pytest.mark.parametrize("text", BROKEN_TEXTS)
def test_a_saved_template_can_always_make_a_quest(guild: Guild, text: str):
    """Refusing the text is fine too, as long as it happens before it is saved."""
    response = guild.post(TEMPLATES, template_body(guild.owner, title=text))
    if response.status_code == 201:
        generate(guild)
    else:
        refused(response, 422)


@BAD_QUESTS
@pytest.mark.parametrize("title", ["a" * 81, "{targets} " * 8], ids=["as it is", "once the targets are filled in"])
def test_a_dailys_title_is_never_too_long(guild: Guild, title: str):
    """Refusing the template and shortening the title are both fine."""
    response = guild.post(TEMPLATES, template_body(guild.owner, title=title, targets=[kill("zombie_villager", one_of(5))]))
    assert response.status_code == 422 or len(generate(guild)["title"]) <= 80


@DAILY_PLACEHOLDERS
def test_a_broken_template_doesnt_stop_the_background_loop(guild: Guild, other_guild: Guild):
    new_template(guild, title="{")
    new_template(other_guild)
    error = None
    try:
        fill_backlog(guild, days=1)
    except ValueError as raised:
        error = raised
    assert error is None
    assert len(ok(other_guild.get(f"{DAILY}/upcoming"))) == 1


# ---------- Generating ----------

def test_todays_daily(guild: Guild):
    new_template(guild)
    quest = generate(guild)
    assert quest["quest_type"] == "daily"
    assert quest["created_by"]["thorny_id"] == guild.owner
    start_time = datetime.fromisoformat(quest["start_time"])
    assert start_time == datetime.combine(today(), datetime.min.time(), tzinfo=timezone.utc)
    assert datetime.fromisoformat(quest["end_time"]) - start_time == timedelta(hours=settings.DAILY_QUEST_DURATION_HOURS)
    assert ok(guild.get(DAILY)) == quest


def test_generating_again_gives_the_same_quest(guild: Guild):
    new_template(guild)
    assert generate(guild) == generate(guild)
    assert len(ok(guild.get(QUESTS))) == 1


def test_a_daily_can_be_read_by_its_date(guild: Guild):
    new_template(guild)
    first, second = generate(guild, 0), generate(guild, 1)
    assert ok(guild.get(DAILY, quest_date=today(1).isoformat())) == second
    assert ok(guild.get(DAILY)) == first
    refused(guild.get(DAILY, quest_date=today(2).isoformat()), 404, "daily quest")


def test_a_past_day_cant_be_generated(guild: Guild):
    new_template(guild)
    refused(guild.post(f"{DAILY}/generate", quest_date=today(-1).isoformat()), 400)


def test_without_enabled_templates_there_is_no_daily(guild: Guild, player: int):
    new_template(guild, enabled=False)
    refused(guild.post(f"{DAILY}/generate"), 404, "daily template")
    refused(guild.get(DAILY), 404, "daily quest")
    refused(guild.post(f"{PROGRESS}/user/{player}/daily"), 404, "daily quest")
    fill_backlog(guild, days=3)
    assert ok(guild.get(f"{DAILY}/upcoming")) == []


def test_every_guild_has_its_own_daily(guild: Guild, other_guild: Guild):
    new_template(guild, title="Mine")
    new_template(other_guild, title="Theirs")
    generate(guild), generate(other_guild)
    assert (ok(guild.get(DAILY))["title"], ok(other_guild.get(DAILY))["title"]) == ("Mine", "Theirs")


def test_the_loop_fills_the_coming_days(guild: Guild):
    first, second = new_template(guild), new_template(guild)
    fill_backlog(guild, days=6)
    upcoming = ok(guild.get(f"{DAILY}/upcoming"))
    assert [day["quest_date"] for day in upcoming] == [today(days).isoformat() for days in range(6)]
    # Never the same template twice in a row, so two templates take turns
    used = [day["template_id"] for day in upcoming]
    assert set(used) == {first["template_id"], second["template_id"]}
    assert all(day != following for day, following in zip(used, used[1:]))

    fill_backlog(guild, days=6)
    assert ok(guild.get(f"{DAILY}/upcoming")) == upcoming


def test_the_loop_only_fills_missing_days(guild: Guild):
    new_template(guild)
    quest = generate(guild, 1)
    fill_backlog(guild, days=3)
    assert [day["quest"] == quest for day in ok(guild.get(f"{DAILY}/upcoming"))] == [False, True, False]


def test_an_edited_daily_is_kept(guild: Guild):
    new_template(guild)
    quest = generate(guild, 1)
    edited = ok(edit(guild, quest, title="Special"))
    fill_backlog(guild, days=2)
    upcoming = ok(guild.get(f"{DAILY}/upcoming"))[1]["quest"]
    assert upcoming == edited
    assert upcoming["last_edited_at"] is not None


@pytest.mark.parametrize("field", ["start_time", "end_time", "quest_type"])
def test_a_dailys_dates_and_type_cant_be_edited(guild: Guild, field: str):
    new_template(guild)
    quest = generate(guild)
    value = "side" if field == "quest_type" else datetime.now(timezone.utc).isoformat()
    refused(edit(guild, quest, title="Changed", **{field: value}), 400)
    assert ok(guild.get(DAILY)) == quest


# ---------- Rolling again ----------

def test_rolling_again_replaces_todays_daily(guild: Guild, player: int):
    new_template(guild)
    old = generate(guild)
    playing = start(guild, accept_daily(guild, player))
    done = finish(guild, accept_daily(guild, other := guild.new_player()))

    new = generate(guild, force=True)
    assert new["quest_id"] != old["quest_id"]
    assert ok(guild.get(DAILY)) == new
    assert len(ok(guild.get(f"{DAILY}/upcoming"))) == 1

    # Whoever was still on the old one lost it and can take the new one, a finished one stays finished
    [dropped] = all_progress(guild, player)
    assert (dropped["progress_id"], dropped["status"], statuses(dropped)) == (
        playing["progress_id"], "abandoned", ["abandoned"],
    )
    assert accept_daily(guild, player)["quest_id"] == new["quest_id"]
    assert all_progress(guild, other) == [done]


def test_a_finished_daily_can_be_followed_by_a_new_one(guild: Guild, player: int):
    """An admin who rolls again gives everyone who was done a second one. That is fine, it should be rare."""
    new_template(guild)
    generate(guild)
    done = finish(guild, accept_daily(guild, player))
    new = generate(guild, force=True)
    second = accept_daily(guild, player)
    assert (second["quest_id"], second["status"]) == (new["quest_id"], "active")
    assert done in all_progress(guild, player)


def test_rolling_again_uses_another_template(guild: Guild):
    new_template(guild, title="A"), new_template(guild, title="B")
    titles = [generate(guild)["title"]] + [generate(guild, force=True)["title"] for _ in range(4)]
    assert all(title != following for title, following in zip(titles, titles[1:]))


@REPLACED_DAILY_IS_LISTED
def test_a_replaced_future_daily_is_not_listed_anymore(guild: Guild):
    new_template(guild)
    generate(guild, 2)
    new = generate(guild, 2, force=True)
    assert [q["quest_id"] for q in ok(guild.get(QUESTS, future=True))] == [new["quest_id"]]


# ---------- Players ----------

def test_accepting_the_daily(guild: Guild, player: int):
    new_template(guild)
    quest = generate(guild)
    progress = accept_daily(guild, player)
    assert (progress["quest_id"], progress["status"], statuses(progress)) == (quest["quest_id"], "active", ["pending"])
    assert active(guild, player, "daily") == progress


def test_accepting_the_daily_again_gives_the_same_progress(guild: Guild, player: int):
    new_template(guild)
    generate(guild)
    progress = start(guild, accept_daily(guild, player))
    assert accept_daily(guild, player) == progress
    assert len(all_progress(guild, player)) == 1


@pytest.mark.parametrize("status", ["completed", "failed", "abandoned"])
def test_a_finished_daily_cant_be_tried_again(guild: Guild, player: int, status: str):
    new_template(guild)
    quest = generate(guild)
    done = finish(guild, accept_daily(guild, player), status)
    assert accept_daily(guild, player) == done
    refused(guild.post(PROGRESS, {"thorny_id": player, "quest_id": quest["quest_id"]}), 409, "quest progress")
    assert all_progress(guild, player) == [done]


@DAILY_ACCEPTED_TWICE
def test_accepting_the_daily_several_times_at_once_gives_one(guild: Guild, player: int):
    new_template(guild)
    generate(guild)
    responses = guild.api.at_once(5, "POST", f"{PROGRESS}/user/{player}/daily", headers=guild.headers)
    assert len({ok(response)["progress_id"] for response in responses}) == 1
    assert len(all_progress(guild, player)) == 1


def test_the_daily_and_a_normal_quest_dont_mix(guild: Guild, player: int):
    new_template(guild)
    generate(guild)
    normal, daily = accept(guild, player, new_quest(guild)), accept_daily(guild, player)
    assert active(guild, player) == normal
    assert active(guild, player, "daily") == daily

    ok(guild.delete(f"{PROGRESS}/user/{player}/active", quest_type="daily"), 204)
    assert active(guild, player, "daily") is None
    assert active(guild, player) == normal


def test_only_a_daily_is_no_normal_quest(guild: Guild, player: int):
    new_template(guild)
    generate(guild)
    accept_daily(guild, player)
    refused(guild.get(f"{PROGRESS}/user/{player}/active"), 404, "quest progress")


@UNKNOWN_IDS
def test_an_unknown_player_cant_accept_the_daily(guild: Guild):
    new_template(guild)
    generate(guild)
    refused(guild.post(f"{PROGRESS}/user/2000000000/daily"), 404, "user")


@OTHER_GUILDS_USERS
def test_a_player_of_another_guild_cant_accept_the_daily(guild: Guild, other_guild: Guild):
    new_template(guild)
    generate(guild)
    refused(guild.post(f"{PROGRESS}/user/{other_guild.owner}/daily"), 404, "user")


# ---------- Around midnight ----------

def test_yesterdays_daily_can_be_finished_first(guild: Guild, player: int):
    new_template(guild)
    make_yesterdays(guild, generate(guild), ends_in=timedelta(hours=1))
    new = generate(guild)
    # They took it yesterday, and it still runs for an hour
    [old] = guild.api.sql("SELECT quest_id FROM quests_v3.daily_quest WHERE guild_id = $1 AND quest_date = $2",
                          guild.guild_id, today(-1))
    unfinished = accept(guild, player, old)

    assert accept_daily(guild, player) == unfinished
    assert active(guild, player, "daily") == unfinished

    finish(guild, unfinished)
    assert accept_daily(guild, player)["quest_id"] == new["quest_id"]


def test_a_new_player_gets_todays_daily_while_yesterdays_still_runs(guild: Guild, player: int):
    new_template(guild)
    make_yesterdays(guild, generate(guild), ends_in=timedelta(hours=1))
    new = generate(guild)
    assert accept_daily(guild, player)["quest_id"] == new["quest_id"]


def test_yesterdays_daily_is_gone_once_it_ends(guild: Guild, player: int):
    new_template(guild)
    old = generate(guild)
    unfinished = accept_daily(guild, player)
    make_yesterdays(guild, old, ends_in=timedelta(minutes=-1))
    new = generate(guild)

    # Also before the background loop has noticed
    assert active(guild, player, "daily") is None
    assert accept_daily(guild, player)["quest_id"] == new["quest_id"]

    guild.api.run(build_quest_progress_service(db).abandon_expired())
    assert [(p["progress_id"] == unfinished["progress_id"], p["status"]) for p in
            sorted(all_progress(guild, player), key=lambda p: p["progress_id"])] == [(True, "abandoned"), (False, "active")]
