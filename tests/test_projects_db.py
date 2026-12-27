"""Projects, their status and wiki page, and the pins on the map."""
from datetime import datetime, timezone

import pytest

from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import EMPTY_TOTALS_ARE_404, OTHER_GUILDS_USERS, UNKNOWN_IDS, WRONG_INPUT

pytestmark = pytest.mark.usefixtures("test_database")

PROJECTS = "/guilds/me/projects"
WIKI = "/guilds/me/wiki"


def project_body(guild: Guild, name: str = "Spawn Village", **fields) -> dict:
    return {"owner_id": guild.owner, "name": name, "description": "A village", "coordinates": [100, 64, -200],
            "dimension": "minecraft:overworld", "pin_id": None, **fields}


def new_project(guild: Guild, name: str = "Spawn Village", **fields) -> dict:
    return ok(guild.post(PROJECTS, project_body(guild, name, **fields)), 201)


def path(project: dict) -> str:
    return f"{PROJECTS}/{project['project_id']}"


def set_status(guild: Guild, project: dict, status: str) -> dict:
    return ok(guild.post(f"{path(project)}/status", {"status": status}), 201)


# ---------- Projects ----------

def test_a_new_project_is_pending(guild: Guild):
    body = project_body(guild)
    project = ok(guild.post(PROJECTS, body), 201)
    for field in ("name", "description", "coordinates", "dimension", "pin_id"):
        assert project[field] == body[field]
    assert project["owner"] == ok(guild.get(f"/guilds/me/users/{guild.owner}"))
    assert (project["status"], project["completed_on"], project["thread_id"]) == ("pending", None, None)
    assert project["started_on"] == datetime.now(timezone.utc).date().isoformat()
    assert ok(guild.get(path(project))) == project
    assert ok(guild.get(PROJECTS)) == [project]


def test_a_new_project_gets_an_unpublished_wiki_page(guild: Guild):
    project = new_project(guild)
    assert project["wiki_slug"] == "spawn_village"
    page = ok(guild.get(f"{WIKI}/spawn_village"))
    assert (page["title"], page["summary"], page["category"], page["published"]) == (
        "Spawn Village", "A village", "projects", False,
    )
    assert page["content"]["data"][0]["content"][0]["text"] == "A village"
    assert page["project"] == project


def test_projects_with_the_same_name_get_their_own_page(guild: Guild, other_guild: Guild):
    assert [new_project(guild)["wiki_slug"] for _ in range(3)] == [
        "spawn_village", "spawn_village_2", "spawn_village_3",
    ]
    assert new_project(other_guild)["wiki_slug"] == "spawn_village"


@pytest.mark.parametrize("missing", ["owner_id", "name", "description", "coordinates", "dimension"])
def test_a_project_needs_everything(guild: Guild, missing: str):
    body = project_body(guild)
    del body[missing]
    refused(guild.post(PROJECTS, body), 422)


@UNKNOWN_IDS
def test_the_owner_must_exist(guild: Guild):
    refused(guild.post(PROJECTS, project_body(guild, owner_id=2_000_000_000)), 400)


@OTHER_GUILDS_USERS
def test_the_owner_must_be_in_the_guild(guild: Guild, other_guild: Guild):
    refused(guild.post(PROJECTS, project_body(guild, owner_id=other_guild.owner)), 400)
    assert ok(guild.get(WIKI)) == []


@WRONG_INPUT
def test_an_unknown_pin_is_refused(guild: Guild):
    refused(guild.post(PROJECTS, project_body(guild, pin_id=2_000_000_000)), 400)


@pytest.mark.parametrize("changes", [
    {"name": "Changed"}, {"description": "Changed"}, {"coordinates": [1, 2, 3], "dimension": "minecraft:the_end"},
    {"thread_id": 123456789012345678}, {"completed_on": "2026-03-10"},
], ids=str)
def test_an_edit_only_changes_what_is_sent(guild: Guild, changes: dict):
    before = new_project(guild)
    other = new_project(guild, "Other")
    assert ok(guild.patch(path(before), changes)) == {**before, **changes}
    assert ok(guild.get(path(before))) == {**before, **changes}
    assert ok(guild.get(path(other))) == other


def test_a_project_can_get_another_owner(guild: Guild):
    steve = guild.new_player("steve")
    edited = ok(guild.patch(path(new_project(guild)), {"owner_id": steve}))
    assert edited["owner"]["username"] == "steve"


@OTHER_GUILDS_USERS
def test_a_project_cant_go_to_another_guild(guild: Guild, other_guild: Guild):
    project = new_project(guild)
    refused(guild.patch(path(project), {"owner_id": other_guild.owner}), 400)
    assert ok(guild.get(path(project))) == project


def test_the_cover_image_comes_from_the_wiki_page(guild: Guild):
    project = new_project(guild)
    ok(guild.patch(f"{WIKI}/{project['wiki_slug']}", {"cover_image": "https://example.com/a.png"}))
    assert ok(guild.get(path(project)))["cover_image"] == "https://example.com/a.png"


def test_an_unknown_or_another_guilds_project_is_not_found(guild: Guild, other_guild: Guild):
    theirs = new_project(other_guild)
    for project in (theirs, {"project_id": 2_000_000_000}):
        refused(guild.get(path(project)), 404, "project")
        refused(guild.patch(path(project), {"name": "Changed"}), 404, "project")
        refused(guild.get(f"{path(project)}/status"), 404, "project")
        refused(guild.post(f"{path(project)}/status", {"status": "ongoing"}), 404, "project")
    assert ok(other_guild.get(path(theirs))) == theirs


def test_projects_are_only_the_guilds_own(guild: Guild, other_guild: Guild):
    new_project(other_guild)
    names = [new_project(guild, name)["name"] for name in ("B", "A")]
    assert [project["name"] for project in ok(guild.get(PROJECTS))] == names


@EMPTY_TOTALS_ARE_404
def test_a_guild_without_projects_has_an_empty_list(guild: Guild):
    assert ok(guild.get(PROJECTS)) == []


# ---------- Status ----------

@pytest.mark.parametrize("status,published", [
    ("ongoing", True), ("completed", True), ("abandoned", False), ("pending", False),
])
def test_accepting_a_project_publishes_its_page(guild: Guild, status: str, published: bool):
    project = new_project(guild)
    saved = set_status(guild, project, status)
    assert saved["status"] == status
    assert ok(guild.get(f"{path(project)}/status")) == saved
    after = ok(guild.get(path(project)))
    assert (after["status"], after["status_since"]) == (status, saved["since"])
    assert ok(guild.get(f"{WIKI}/{project['wiki_slug']}"))["published"] is published


def test_the_last_status_counts(guild: Guild):
    project = new_project(guild)
    for status in ("ongoing", "abandoned", "ongoing", "completed"):
        set_status(guild, project, status)
    assert ok(guild.get(path(project)))["status"] == "completed"


def test_an_abandoned_project_keeps_its_published_page(guild: Guild):
    project = new_project(guild)
    set_status(guild, project, "ongoing"), set_status(guild, project, "abandoned")
    assert ok(guild.get(f"{WIKI}/{project['wiki_slug']}"))["published"] is True


def test_an_unknown_status_is_refused(guild: Guild):
    project = new_project(guild)
    refused(guild.post(f"{path(project)}/status", {"status": "paused"}), 422)
    assert ok(guild.get(path(project)))["status"] == "pending"


# ---------- Pins. They don't belong to a guild yet ----------

PIN = {"name": "Bakery", "description": "Bread", "coordinates": [1, 64, 2], "dimension": "minecraft:overworld",
       "pin_type": "shop"}


@pytest.fixture
def no_pins(guild: Guild) -> None:
    guild.api.sql("UPDATE projects.project SET pin_id = NULL")
    guild.api.sql("DELETE FROM projects.pins")


@pytest.fixture
def pin(guild: Guild, no_pins: None) -> dict:
    return ok(guild.post("/pins", PIN), 201)


def test_a_new_pin_is_saved_as_sent(guild: Guild, pin: dict):
    assert pin == {"id": pin["id"], **PIN}
    assert ok(guild.get(f"/pins/{pin['id']}")) == pin
    assert ok(guild.get("/pins")) == [pin]


@pytest.mark.parametrize("missing", list(PIN))
def test_a_pin_needs_everything(guild: Guild, missing: str):
    refused(guild.post("/pins", {field: value for field, value in PIN.items() if field != missing}), 422)


@pytest.mark.parametrize("changes", [{"name": "Butcher"}, {"coordinates": [5, 6, 7]}, {"pin_type": "farm"}], ids=str)
def test_an_edit_of_a_pin_only_changes_what_is_sent(guild: Guild, pin: dict, changes: dict):
    assert ok(guild.patch(f"/pins/{pin['id']}", changes)) == {**pin, **changes}
    assert ok(guild.get(f"/pins/{pin['id']}")) == {**pin, **changes}


def test_an_unknown_pin_is_not_found(guild: Guild):
    refused(guild.get("/pins/2000000000"), 404, "pin")
    refused(guild.patch("/pins/2000000000", {"name": "Changed"}), 404, "pin")


def test_a_project_can_be_shown_as_a_pin(guild: Guild, pin: dict):
    assert new_project(guild, pin_id=pin["id"])["pin_id"] == pin["id"]


@EMPTY_TOTALS_ARE_404
def test_without_pins_the_list_is_empty(guild: Guild, no_pins: None):
    assert ok(guild.get("/pins")) == []
