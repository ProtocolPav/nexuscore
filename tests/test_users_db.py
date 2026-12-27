"""Users: adding, finding, editing and listing them, and their profile, playtime and interactions."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers.activity import interact, session
from tests.helpers.api import Guild, ok, refused
from tests.helpers.known_bugs import CANT_CLEAR_FIELDS, EMPTY_TOTALS_ARE_404, FAR_AWAY_COORDINATES

pytestmark = pytest.mark.usefixtures("test_database")

USERS = "/guilds/me/users"


def user(guild: Guild, thorny_id: int) -> dict:
    return ok(guild.get(f"{USERS}/{thorny_id}"))


def listed(guild: Guild, **filters) -> list[str]:
    """The usernames in the list, in order."""
    return [found["username"] for found in ok(guild.get(USERS, **filters))["items"]]


# ---------- One user ----------

def test_a_new_user_starts_with_nothing(guild: Guild):
    created = ok(guild.post(USERS, {"user_id": 123456789012345678, "username": "steve"}), 201)
    assert (created["user_id"], created["username"], created["guild_id"]) == (
        123456789012345678, "steve", guild.guild_id,
    )
    assert (created["balance"], created["level"], created["xp"], created["active"]) == (0, 0, 0, True)
    assert created["gamertag"] is created["whitelist"] is created["birthday"] is created["location"] is None
    assert created["profile"]["character_name"] == "My Character"
    assert user(guild, created["thorny_id"]) == created


@pytest.mark.parametrize("body", [{}, {"username": "steve"}, {"user_id": "steve", "username": "steve"}], ids=str)
def test_a_user_needs_a_discord_id(guild: Guild, body: dict):
    refused(guild.post(USERS, body), 422)


def test_an_unknown_user_is_not_found(guild: Guild):
    path = f"{USERS}/2000000000"
    refused(guild.get(path), 404, "user")
    refused(guild.patch(path, {"balance": 1}), 404, "user")
    refused(guild.get(f"{path}/playtime"), 404, "user")
    refused(guild.get(f"{path}/interactions"), 404, "user")


def test_another_guilds_user_is_not_found(guild: Guild, other_guild: Guild):
    path = f"{USERS}/{other_guild.owner}"
    before = user(other_guild, other_guild.owner)
    refused(guild.get(path), 404, "user")
    refused(guild.patch(path, {"balance": 1}), 404, "user")
    refused(guild.patch(f"{path}/profile", {"slogan": "Hi"}), 404, "profile")
    refused(guild.get(USERS + "/lookup", discord_id=before["user_id"]), 404, "user")
    assert user(other_guild, other_guild.owner) == before


@pytest.mark.parametrize("changes", [
    {"username": "alex"}, {"birthday": "2000-02-29"}, {"balance": 500}, {"active": False}, {"role": "Owner"},
    {"patron": True}, {"level": 5, "xp": 20, "required_xp": 900}, {"last_message": "2026-03-10T12:00:00Z"},
    {"gamertag": "Alex 123", "whitelist": "Alex 123"}, {"location": [-120, 64, 3000], "dimension": "minecraft:nether"},
    {"hidden": True}, {"xuid": "2535400000000000"},
], ids=lambda changes: ", ".join(changes))
def test_an_edit_only_changes_what_is_sent(guild: Guild, changes: dict):
    before = user(guild, guild.owner)
    edited = ok(guild.patch(f"{USERS}/{guild.owner}", changes))
    assert edited == {**before, **changes}
    assert user(guild, guild.owner) == edited


@pytest.mark.parametrize("changes", [
    {"balance": "a lot"}, {"birthday": "2001-02-29"}, {"location": [1, 2]}, {"active": "maybe"},
], ids=str)
def test_a_bad_edit_is_refused(guild: Guild, changes: dict):
    before = user(guild, guild.owner)
    refused(guild.patch(f"{USERS}/{guild.owner}", changes), 422)
    assert user(guild, guild.owner) == before


@FAR_AWAY_COORDINATES
def test_a_player_can_be_far_away(guild: Guild):
    edited = ok(guild.patch(f"{USERS}/{guild.owner}", {"location": [40_000, 64, -40_000]}))
    assert edited["location"] == [40_000, 64, -40_000]


@CANT_CLEAR_FIELDS
def test_a_player_can_be_taken_off_the_whitelist(guild: Guild):
    """The route promises that a `whitelist` of null is saved."""
    player = guild.new_player(whitelist="Steve")
    ok(guild.patch(f"{USERS}/{player}", {"whitelist": None}))
    assert user(guild, player)["whitelist"] is None


def test_put_works_the_same_as_patch(guild: Guild):
    before = user(guild, guild.owner)
    assert ok(guild.request("PUT", f"{USERS}/{guild.owner}", json={"balance": 5})) == {**before, "balance": 5}


# ---------- Finding one ----------

def test_a_user_can_be_found_in_three_ways(guild: Guild):
    guild.new_player("someone", gamertag="Other", whitelist="Other")
    steve = user(guild, guild.new_player("steve", gamertag="Steve", whitelist="Old Steve"))
    for lookup in ({"gamertag": "Steve"}, {"whitelist": "Old Steve"}, {"discord_id": steve["user_id"]}):
        assert ok(guild.get(f"{USERS}/lookup", **lookup)) == steve


@pytest.mark.parametrize("lookup", [{"gamertag": "Nobody"}, {"whitelist": "Nobody"}, {"discord_id": 1}], ids=str)
def test_looking_up_nobody_is_not_found(guild: Guild, lookup: dict):
    refused(guild.get(f"{USERS}/lookup", **lookup), 404, "user")


@pytest.mark.parametrize("lookup", [{}, {"gamertag": "Steve", "discord_id": 1}], ids=["nothing", "two at once"])
def test_a_lookup_needs_exactly_one_value(guild: Guild, lookup: dict):
    refused(guild.get(f"{USERS}/lookup", **lookup), 400)


# ---------- Profile ----------

def test_a_profile_edit_only_changes_what_is_sent(guild: Guild):
    path = f"{USERS}/{guild.owner}/profile"
    before = ok(guild.get(path))
    changes = {"slogan": "Hi", "character_age": 30, "valor": 6, "agility": 0}
    edited = ok(guild.patch(path, changes))
    assert edited == {**before, **changes}
    assert ok(guild.get(path)) == user(guild, guild.owner)["profile"] == edited


@pytest.mark.parametrize("changes", [{"valor": 7}, {"valor": -1}, {"slogan": "a" * 36}, {"aboutme": "a" * 301}],
                         ids=["skill above 6", "negative skill", "long slogan", "long text"])
def test_a_bad_profile_edit_is_refused(guild: Guild, changes: dict):
    refused(guild.patch(f"{USERS}/{guild.owner}/profile", changes), 422)


# ---------- Lists ----------

@pytest.fixture
def people(guild: Guild) -> dict[str, int]:
    """Five users and the owner, by name. Dave has left."""
    def birthday(days: int) -> str:
        """A birthday that is that many days from now."""
        return (datetime.now(timezone.utc) + timedelta(days=days)).replace(year=2000).date().isoformat()

    return {"owner": guild.owner, **{name: guild.new_player(name, **fields) for name, fields in {
        "anna": {"gamertag": "Zed_1", "whitelist": "Zed_1", "level": 3, "balance": 10, "role": "Admin",
                 "birthday": birthday(0)},
        "Bob": {"gamertag": "Ann%", "level": 7, "balance": 30, "patron": True, "xuid": "42",
                "birthday": birthday(-1)},
        "carl": {"level": 7, "balance": 20, "hidden": True, "dimension": "minecraft:nether",
                 "last_message": "2025-06-01T12:00:00Z"},
        "Dave": {"active": False, "level": 99},
        "eve": {"level": 1, "birthday": birthday(20)},
    }.items()}}


def test_the_list_has_whole_users(guild: Guild, people: dict[str, int]):
    page = ok(guild.get(USERS))
    assert page["items"] == [user(guild, people[name]) for name in ("owner", "anna", "Bob", "carl", "eve")]
    assert (page["total"], page["item_length"], page["next_cursor"]) == (5, 5, None)


@pytest.mark.parametrize("filters,names", [
    ({"active": False}, ["Dave"]),
    ({"search": "ANN"}, ["anna", "Bob"]),
    ({"search": "n%"}, ["Bob"]),
    ({"search": "d_1"}, ["anna"]),
    ({"search": "nobody"}, []),
    ({"gamertags": ["zed_1", "ANN%"]}, ["anna", "Bob"]),
    ({"xuids": ["42"]}, ["Bob"]),
    ({"patron": True}, ["Bob"]),
    ({"roles": ["Admin"]}, ["anna"]),
    ({"whitelisted": True}, ["anna"]),
    ({"has_gamertag": False}, ["owner", "carl", "eve"]),
    ({"hidden": True}, ["carl"]),
    ({"has_birthday": False}, ["owner", "carl"]),
    ({"birthday_upcoming_days": 0}, ["anna"]),
    ({"birthday_upcoming_days": 20}, ["anna", "eve"]),
    ({"level_min": 3, "level_max": 7}, ["anna", "Bob", "carl"]),
    ({"balance_min": 20}, ["Bob", "carl"]),
    ({"balance_max": 10}, ["owner", "anna", "eve"]),
    ({"dimensions": ["minecraft:nether"]}, ["carl"]),
    ({"last_message_before": "2025-06-01T12:00:00Z"}, ["carl"]),
    ({"last_message_after": "2025-06-01T12:00:01Z"}, ["owner", "anna", "Bob", "eve"]),
    ({"level_min": 7, "patron": True}, ["Bob"]),
], ids=str)
def test_filters(guild: Guild, people: dict[str, int], filters: dict, names: list[str]):
    assert listed(guild, **filters) == names


def test_filters_on_ids(guild: Guild, people: dict[str, int]):
    assert listed(guild, thorny_ids=[people["eve"], people["anna"]]) == ["anna", "eve"]
    assert listed(guild, user_ids=[user(guild, people["Bob"])["user_id"]]) == ["Bob"]


def test_filters_on_the_join_date(guild: Guild, people: dict[str, int]):
    guild.api.sql("UPDATE users.user SET join_date = '2024-05-05' WHERE thorny_id = $1", people["anna"])
    assert listed(guild, joined_before="2024-05-05") == ["anna"]
    assert listed(guild, joined_after="2024-05-05", joined_before="2024-05-05") == ["anna"]
    assert listed(guild, joined_after="2024-05-06") == ["owner", "Bob", "carl", "eve"]


def test_filter_on_the_birthday_month(guild: Guild):
    guild.new_player("march", birthday="2000-03-31"), guild.new_player("april", birthday="2000-04-01")
    assert listed(guild, birthday_month=3) == ["march"]


@pytest.mark.parametrize("sort_by,names", [
    ("thorny_id", ["owner", "anna", "Bob", "carl", "eve"]),
    ("username", ["anna", "Bob", "carl", "eve", "owner"]),
    # Whoever has no gamertag comes last, either way
    ("gamertag", ["Bob", "anna", "owner", "carl", "eve"]),
    ("level", ["owner", "eve", "anna", "Bob", "carl"]),
    ("balance", ["owner", "eve", "anna", "carl", "Bob"]),
    # Today, in 20 days, and yesterday, which is in a year
    ("birthday", ["anna", "eve", "Bob", "owner", "carl"]),
])
def test_sorting(guild: Guild, people: dict[str, int], sort_by: str, names: list[str]):
    assert listed(guild, sort_by=sort_by) == names


@pytest.mark.parametrize("sort_by,names", [
    ("gamertag", ["anna", "Bob", "eve", "carl", "owner"]),
    ("level", ["carl", "Bob", "anna", "eve", "owner"]),
])
def test_sorting_backwards(guild: Guild, people: dict[str, int], sort_by: str, names: list[str]):
    assert listed(guild, sort_by=sort_by, sort_order="desc") == names


@pytest.mark.parametrize("sort_order", ["asc", "desc"])
@pytest.mark.parametrize("sort_by", ["thorny_id", "username", "gamertag", "join_date", "level", "balance",
                                     "last_message", "birthday"])
def test_going_through_the_pages_gives_everyone_once(guild: Guild, people: dict[str, int], sort_by: str,
                                                     sort_order: str):
    sorting = {"sort_by": sort_by, "sort_order": sort_order}
    names, cursor = [], None
    for _ in range(5):
        page = ok(guild.get(USERS, limit=1, **sorting, **({"cursor": cursor} if cursor else {})))
        assert (page["total"], page["item_length"]) == (5, 1)
        names += [found["username"] for found in page["items"]]
        cursor = page["next_cursor"]
    assert cursor is None
    assert names == listed(guild, **sorting)


@pytest.mark.parametrize("changed", [{"sort_by": "level"}, {"sort_order": "desc"}, {"patron": False}], ids=str)
def test_a_cursor_only_works_with_the_same_list(guild: Guild, people: dict[str, int], changed: dict):
    cursor = ok(guild.get(USERS, limit=1))["next_cursor"]
    refused(guild.get(USERS, limit=1, cursor=cursor, **changed), 400)


@pytest.mark.parametrize("cursor", ["nonsense", "e30", "W10", "é"], ids=["text", "empty object", "list", "accent"])
def test_a_broken_cursor_is_refused(guild: Guild, cursor: str):
    refused(guild.get(USERS, cursor=cursor), 400)


@pytest.mark.parametrize("filters,status", [
    ({"limit": 0}, 422), ({"limit": 101}, 422), ({"sort_by": "password"}, 422), ({"birthday_month": 13}, 422),
    ({"level_min": 5, "level_max": 4}, 400), ({"balance_min": 5, "balance_max": 4}, 400),
    ({"joined_after": "2025-01-02", "joined_before": "2025-01-01"}, 400),
], ids=str)
def test_impossible_lists_are_refused(guild: Guild, filters: dict, status: int):
    refused(guild.get(USERS, **filters), status)


def test_the_list_only_has_the_guilds_own_users(guild: Guild, other_guild: Guild):
    other_guild.new_player("stranger")
    assert listed(guild) == ["owner"]
    assert listed(guild, thorny_ids=[other_guild.owner]) == []


# ---------- Playtime and interactions ----------

def test_playtime(guild: Guild):
    now = datetime.now(timezone.utc)
    session(guild, guild.owner, now - timedelta(days=1), seconds=600)
    session(guild, guild.owner, now - timedelta(days=400), seconds=60)
    session(guild, guild.new_player(), now - timedelta(days=1), seconds=5)

    playtime = ok(guild.get(f"{USERS}/{guild.owner}/playtime"))
    assert (playtime["thorny_id"], playtime["total"], playtime["session"]) == (guild.owner, 660, None)
    # Newest first
    assert [day["playtime"] for day in playtime["daily"]] == [600, 60]
    assert [day["day"] for day in playtime["daily"]][0] == (now - timedelta(days=1)).date().isoformat()
    assert [month["playtime"] for month in playtime["monthly"]] == [600, 60]


def test_an_online_player_has_a_session(guild: Guild):
    started = datetime.now(timezone.utc) - timedelta(minutes=5)
    session(guild, guild.owner, started)
    playtime = ok(guild.get(f"{USERS}/{guild.owner}/playtime"))
    assert datetime.fromisoformat(playtime["session"]) == started
    assert playtime["total"] == 0


def test_interactions(guild: Guild):
    for action, reference, times in [("mine", "stone", 3), ("mine", "dirt", 5), ("place", "dirt", 1),
                                     ("kill", "zombie", 2), ("die", "fall", 1), ("use", "chest", 4)]:
        for _ in range(times):
            interact(guild, guild.owner, action, f"minecraft:{reference}")
    interact(guild, guild.new_player(), "mine", "minecraft:stone")

    summary = ok(guild.get(f"{USERS}/{guild.owner}/interactions"))
    assert summary["totals"] == {"mine": 8, "place": 1, "kill": 2, "die": 1, "use": 4}
    # Most first
    assert summary["blocks_mined"] == [
        {"type": "mine", "reference": "minecraft:dirt", "count": 5},
        {"type": "mine", "reference": "minecraft:stone", "count": 3},
    ]
    assert [summary[name][0]["count"] for name in ("blocks_placed", "kills", "deaths", "uses")] == [1, 2, 1, 4]


@EMPTY_TOTALS_ARE_404
def test_a_new_player_has_no_playtime(guild: Guild):
    playtime = ok(guild.get(f"{USERS}/{guild.owner}/playtime"))
    assert (playtime["total"], playtime["session"], playtime["daily"], playtime["monthly"]) == (0, None, [], [])


@EMPTY_TOTALS_ARE_404
def test_a_player_who_never_died_has_interactions(guild: Guild):
    interact(guild, guild.owner, "mine", "minecraft:stone")
    summary = ok(guild.get(f"{USERS}/{guild.owner}/interactions"))
    assert (summary["totals"]["mine"], summary["totals"]["die"], summary["deaths"]) == (1, 0, [])
