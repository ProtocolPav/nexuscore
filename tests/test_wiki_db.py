"""Wiki pages: writing, reading, editing and finding them."""
import pytest

from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import CANT_CLEAR_FIELDS, OTHER_GUILDS_USERS, STALE_UPDATED_AT, UNKNOWN_IDS, WRONG_INPUT

pytestmark = pytest.mark.usefixtures("test_database")

WIKI = "/guilds/me/wiki"


def text(words: str) -> list[dict]:
    return [{"type": "paragraph", "content": [{"type": "text", "text": words, "styles": {}}]}]


def content(edited_by: int, words: str = "Hello", note: str = "First version") -> dict:
    return {"edited_by": edited_by, "editor_type": "blocknote", "change_note": note, "data": text(words)}


def page_body(guild: Guild, slug: str = "spawn", **fields) -> dict:
    return {
        "author_id": guild.owner, "slug": slug, "title": slug.title(), "summary": "About it", "category": "places",
        "tags": ["town"], "cover_image": None, "published": True, "locked": False, "content": content(guild.owner),
        **fields,
    }


def new_page(guild: Guild, slug: str = "spawn", **fields) -> dict:
    return ok(guild.post(WIKI, page_body(guild, slug, **fields)), 201)


def pages(guild: Guild, **filters) -> list[str]:
    return [page["slug"] for page in ok(guild.get(WIKI, **filters))]


def versions(guild: Guild, slug: str) -> list[tuple[int, str]]:
    """Every saved version of a page and what changed in it."""
    return [(row["version"], row["change_note"]) for row in guild.api.sql("""
        SELECT c.version, c.change_note FROM wiki.content c JOIN wiki.page p USING (page_id)
        WHERE p.guild_id = $1 AND p.slug = $2 ORDER BY c.version
    """, guild.guild_id, slug)]


# ---------- Writing ----------

def test_a_new_page_is_saved_as_sent(guild: Guild):
    editor = guild.new_player("editor")
    body = page_body(guild, cover_image="https://example.com/a.png", content=content(editor, "Ünïcödé 🐝"))
    created = ok(guild.post(WIKI, body), 201)
    for field in ("slug", "title", "summary", "category", "tags", "cover_image", "published", "locked"):
        assert created[field] == body[field]
    assert (created["author"]["thorny_id"], created["project"]) == (guild.owner, None)
    assert created["content"]["edited_by"]["thorny_id"] == editor
    assert (created["content"]["version"], created["content"]["data"]) == (1, text("Ünïcödé 🐝"))
    assert (created["content"]["change_note"], created["content"]["editor_type"]) == ("First version", "blocknote")
    assert ok(guild.get(f"{WIKI}/spawn")) == created


@pytest.mark.parametrize("missing", ["author_id", "slug", "title", "category", "tags", "published", "content"])
def test_a_page_needs_everything(guild: Guild, missing: str):
    body = page_body(guild)
    del body[missing]
    refused(guild.post(WIKI, body), 422)


def test_a_slug_is_only_used_once_per_guild(guild: Guild, other_guild: Guild):
    first = new_page(guild)
    refused(guild.post(WIKI, page_body(guild, title="Another")), 409, "wiki page")
    new_page(other_guild, title="Theirs")
    assert ok(guild.get(f"{WIKI}/spawn")) == first


@UNKNOWN_IDS
@pytest.mark.parametrize("who", ["author", "editor"])
def test_the_author_and_editor_must_exist(guild: Guild, who: str):
    fields = {"author_id": 2_000_000_000} if who == "author" else {"content": content(2_000_000_000)}
    refused(guild.post(WIKI, page_body(guild, **fields)), 400)


@OTHER_GUILDS_USERS
@pytest.mark.parametrize("who", ["author", "editor"])
def test_the_author_and_editor_must_be_in_the_guild(guild: Guild, other_guild: Guild, who: str):
    fields = {"author_id": other_guild.owner} if who == "author" else {"content": content(other_guild.owner)}
    refused(guild.post(WIKI, page_body(guild, **fields)), 400)
    assert versions(guild, "spawn") == []


# ---------- Reading ----------

def test_an_unknown_or_another_guilds_page_is_not_found(guild: Guild, other_guild: Guild):
    theirs = new_page(other_guild)
    for slug in ("spawn", "nothing"):
        refused(guild.get(f"{WIKI}/{slug}"), 404, "wiki page")
        refused(guild.patch(f"{WIKI}/{slug}", {"title": "Changed"}), 404, "wiki page")
    assert pages(guild) == []
    assert ok(other_guild.get(f"{WIKI}/spawn")) == theirs


# ---------- Editing ----------

@pytest.mark.parametrize("changes", [
    {"title": "Changed", "summary": "Changed"}, {"category": "people"}, {"tags": []}, {"tags": ["a", "b"]},
    {"cover_image": "https://example.com/b.png"}, {"published": False}, {"locked": True},
], ids=str)
def test_an_edit_only_changes_what_is_sent(guild: Guild, changes: dict):
    before = new_page(guild)
    ok(guild.patch(f"{WIKI}/spawn", changes))
    after = ok(guild.get(f"{WIKI}/spawn"))
    assert after.pop("updated_at") > before.pop("updated_at")
    assert after == {**before, **changes}
    # Only new content makes a new version
    assert versions(guild, "spawn") == [(1, "First version")]


@STALE_UPDATED_AT
def test_an_edit_answers_with_the_saved_page(guild: Guild):
    new_page(guild)
    assert ok(guild.patch(f"{WIKI}/spawn", {"title": "Changed"})) == ok(guild.get(f"{WIKI}/spawn"))


@CANT_CLEAR_FIELDS
@pytest.mark.parametrize("field", ["summary", "cover_image"])
def test_a_summary_or_cover_image_can_be_removed(guild: Guild, field: str):
    new_page(guild, cover_image="https://example.com/a.png")
    ok(guild.patch(f"{WIKI}/spawn", {field: None}))
    assert ok(guild.get(f"{WIKI}/spawn"))[field] is None


def test_new_content_is_a_new_version(guild: Guild):
    before = new_page(guild)
    editor = guild.new_player("editor")
    edited = ok(guild.patch(f"{WIKI}/spawn", {"content": content(editor, "Bye", note="Second")}))
    assert (edited["content"]["version"], edited["content"]["data"]) == (2, text("Bye"))
    assert edited["content"]["edited_by"]["thorny_id"] == editor
    assert (edited["title"], edited["author"]) == (before["title"], before["author"])
    # The old version isn't lost
    assert versions(guild, "spawn") == [(1, "First version"), (2, "Second")]


def test_two_people_saving_at_once_dont_overwrite_each_other(guild: Guild):
    new_page(guild)
    responses = guild.api.at_once(4, "PATCH", f"{WIKI}/spawn", headers=guild.headers,
                                  json={"content": content(guild.owner, note="Edit")})
    statuses = [response.status_code for response in responses]
    assert set(statuses) <= {200, 409}
    saved = [version for version, _ in versions(guild, "spawn")]
    assert saved == list(range(1, statuses.count(200) + 2))


def test_a_refused_edit_changes_nothing(guild: Guild):
    before = new_page(guild)
    refused(guild.patch(f"{WIKI}/spawn", {"title": "Changed", "content": {"data": "text"}}), 422)
    assert ok(guild.get(f"{WIKI}/spawn")) == before


@UNKNOWN_IDS
def test_an_unknown_player_cant_edit(guild: Guild):
    new_page(guild)
    refused(guild.patch(f"{WIKI}/spawn", {"content": content(2_000_000_000)}), 400)


@OTHER_GUILDS_USERS
def test_a_player_of_another_guild_cant_edit(guild: Guild, other_guild: Guild):
    new_page(guild)
    refused(guild.patch(f"{WIKI}/spawn", {"content": content(other_guild.owner)}), 400)
    assert versions(guild, "spawn") == [(1, "First version")]


# ---------- Lists ----------

@pytest.fixture
def library(guild: Guild) -> None:
    new_page(guild, "castle", tags=["town", "old"])
    new_page(guild, "bakery", category="shops", tags=["food"])
    new_page(guild, "attic", published=False, tags=["old"])
    ok(guild.patch(f"{WIKI}/castle", {"summary": "Edited last"}))


@pytest.mark.parametrize("filters,slugs", [
    ({}, ["attic", "bakery", "castle"]),
    ({"published": True}, ["bakery", "castle"]),
    ({"published": False}, ["attic"]),
    ({"category": "shops"}, ["bakery"]),
    ({"tags": ["old"]}, ["attic", "castle"]),
    ({"tags": ["food", "town"]}, ["bakery", "castle"]),
    ({"search": "ER"}, ["bakery"]),
    ({"search": "nothing"}, []),
    ({"category": "places", "published": True}, ["castle"]),
], ids=str)
def test_filters(guild: Guild, library: None, filters: dict, slugs: list[str]):
    assert pages(guild, sort_by="title", sort_order="asc", **filters) == slugs


@pytest.mark.parametrize("sort_by,slugs", [
    ("title", ["attic", "bakery", "castle"]),
    ("created_at", ["castle", "bakery", "attic"]),
    ("updated_at", ["bakery", "attic", "castle"]),
])
def test_sorting(guild: Guild, library: None, sort_by: str, slugs: list[str]):
    assert pages(guild, sort_by=sort_by, sort_order="asc") == slugs
    assert pages(guild, sort_by=sort_by, sort_order="desc") == slugs[::-1]
    # Newest first, unless asked otherwise
    assert pages(guild, sort_by=sort_by) == slugs[::-1]


def test_paging(guild: Guild, library: None):
    assert [pages(guild, sort_by="title", sort_order="asc", page=page, page_size=2) for page in (1, 2, 3)] == [
        ["attic", "bakery"], ["castle"], [],
    ]


def test_an_unknown_sort_is_refused(guild: Guild):
    refused(guild.get(WIKI, sort_by="author_id"), 422)


@WRONG_INPUT
@pytest.mark.parametrize("paging", [{"page": 0}, {"page": -1}, {"page_size": 0}, {"page_size": -1}], ids=str)
def test_a_page_below_1_is_refused(guild: Guild, paging: dict):
    refused(guild.get(WIKI, **paging), 422)
