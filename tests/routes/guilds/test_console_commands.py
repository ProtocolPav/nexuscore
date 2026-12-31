"""The console command log: saving a command before it is sent, saving its result, and reading the log."""
from datetime import datetime, timedelta, timezone

import asyncpg
import pytest

from src.models.auth import Scope
from tests.helpers.api import Guild, ok, refused, token

COMMANDS = "/guilds/me/console-commands"
DISCORD_ID = 266202793143042048
MAX_ID = 2 ** 63 - 1


@pytest.fixture
def admin(guild: Guild) -> int:
    """The Discord ID of someone who may send commands."""
    return new_admin(guild)[1]


def new_admin(guild: Guild, role: str = "Community Manager") -> tuple[int, int]:
    """The ThornyID and Discord ID of a new user with this role."""
    thorny_id = guild.new_player(role=role)
    return thorny_id, ok(guild.get(f"/guilds/me/users/{thorny_id}"))["user_id"]


def log(guild: Guild, discord_id: int | str, command: str = "say hi") -> dict:
    return ok(guild.post(COMMANDS, {"discord_id": discord_id, "command": command}), 201)


def finish(guild: Guild, command: dict, status: str = "sent", error: str | None = None):
    return guild.post(f"{COMMANDS}/{command['id']}/result", {"status": status, "error": error})


def listed(guild: Guild, **filters) -> list[dict]:
    """The log, newest first."""
    return ok(guild.get(COMMANDS, **filters))["items"]


def log_at(guild: Guild, discord_id: int, command: str, time: datetime, status: str = "sent") -> None:
    guild.api.sql(
        'INSERT INTO events.console_commands (guild_id, discord_id, command, "time", status) VALUES ($1, $2, $3, $4, $5)',
        guild.guild_id, discord_id, command, time, status,
    )


# ---------- Logging a command ----------

@pytest.mark.parametrize("role", ["Owner", "Community Manager"])
def test_an_admins_command_is_logged_as_pending(guild: Guild, role: str):
    thorny_id, discord_id = new_admin(guild, role)
    before = datetime.now(timezone.utc) - timedelta(seconds=5)

    command = log(guild, discord_id, "/give @a minecraft:dirt 1")

    assert command["discord_id"] == str(discord_id)
    assert command["thorny_id"] == thorny_id
    assert command["command"] == "/give @a minecraft:dirt 1"
    assert (command["status"], command["error"]) == ("pending", None)
    assert before < datetime.fromisoformat(command["time"]) < before + timedelta(seconds=30)
    assert listed(guild) == [command]


@pytest.mark.parametrize("text", [
    "/say <b>hi</b> & 'bye'; DROP TABLE x --", "  say spaces around  ", "say one\nsay two", "say §lÞórný 🐝", "x" * 10_000,
], ids=["markup", "spaces", "line break", "symbols", "longest"])
def test_the_text_is_kept_exactly(guild: Guild, admin: int, text: str):
    assert log(guild, admin, text)["command"] == text
    assert listed(guild)[0]["command"] == text


def test_a_discord_id_keeps_every_digit(guild: Guild):
    """JavaScript rounds numbers this large, so it is sent and returned as text."""
    assert log(guild, "266202793143042049")["discord_id"] == "266202793143042049"
    assert listed(guild)[0]["discord_id"] == "266202793143042049"


@pytest.mark.parametrize("role", ["Dweller", "owner", None])
def test_someone_without_permission_is_logged_as_rejected(guild: Guild, role: str | None):
    thorny_id = guild.new_player(**({"role": role} if role else {}))
    discord_id = ok(guild.get(f"/guilds/me/users/{thorny_id}"))["user_id"]

    command = log(guild, discord_id, "op me")

    assert (command["status"], command["thorny_id"], command["command"]) == ("rejected", thorny_id, "op me")
    assert listed(guild) == [command]


def test_someone_who_isnt_a_user_is_logged_as_rejected(guild: Guild):
    command = log(guild, DISCORD_ID)
    assert (command["status"], command["discord_id"], command["thorny_id"]) == ("rejected", str(DISCORD_ID), None)


def test_an_admin_of_another_guild_is_rejected(guild: Guild, other_guild: Guild):
    _, discord_id = new_admin(other_guild, "Owner")
    command = log(guild, discord_id)
    assert (command["status"], command["thorny_id"]) == ("rejected", None)
    assert listed(other_guild) == []


@pytest.mark.parametrize("body", [
    {}, {"discord_id": DISCORD_ID}, {"command": "say hi"},
    {"discord_id": None, "command": "say hi"}, {"discord_id": DISCORD_ID, "command": None},
    {"discord_id": "steve", "command": "say hi"}, {"discord_id": 0, "command": "say hi"},
    {"discord_id": -1, "command": "say hi"}, {"discord_id": MAX_ID + 1, "command": "say hi"},
    {"discord_id": DISCORD_ID, "command": ""}, {"discord_id": DISCORD_ID, "command": " \n "},
    {"discord_id": DISCORD_ID, "command": "x" * 10_001}, {"discord_id": DISCORD_ID, "command": "say \x00"},
    {"discord_id": DISCORD_ID, "command": 5},
], ids=lambda body: str(body)[:60])
def test_a_bad_command_is_refused(guild: Guild, body: dict):
    refused(guild.post(COMMANDS, body), 422)
    assert listed(guild) == []


def test_the_highest_discord_id_fits(guild: Guild):
    assert log(guild, MAX_ID)["discord_id"] == str(MAX_ID)


def test_the_status_cant_be_chosen_when_logging(guild: Guild):
    command = ok(guild.post(COMMANDS, {
        "discord_id": DISCORD_ID, "command": "say hi", "status": "pending", "thorny_id": guild.owner,
    }), 201)
    assert (command["status"], command["thorny_id"]) == ("rejected", None)


def test_the_same_command_twice_is_two_entries(guild: Guild, admin: int):
    body = {"discord_id": admin, "command": "say hi"}
    for response in guild.api.at_once(5, "POST", COMMANDS, json=body, headers=guild.headers):
        ok(response, 201)
    assert len(listed(guild)) == 5


# ---------- The result ----------

@pytest.mark.parametrize("status,error", [
    ("sent", None), ("failed", "The server isn't running"), ("unknown", "Geode didn't answer in time"),
])
def test_a_pending_command_gets_its_result(guild: Guild, admin: int, status: str, error: str | None):
    command = log(guild, admin)
    finished = ok(finish(guild, command, status, error))
    assert finished == {**command, "status": status, "error": error}
    assert listed(guild) == [finished]


@pytest.mark.parametrize("status", ["sent", "failed", "unknown"])
def test_a_result_is_final(guild: Guild, admin: int, status: str):
    finished = ok(finish(guild, log(guild, admin), status))
    for second in ("sent", "failed", "unknown"):
        assert refused(finish(guild, finished, second), 409)["status"] == status
    assert listed(guild) == [finished]


def test_a_rejected_command_cant_get_a_result(guild: Guild):
    command = log(guild, DISCORD_ID)
    assert refused(finish(guild, command), 409)["status"] == "rejected"
    assert listed(guild) == [command]


def test_only_one_of_several_results_at_once_counts(guild: Guild, admin: int):
    command = log(guild, admin)
    responses = guild.api.at_once(
        5, "POST", f"{COMMANDS}/{command['id']}/result", json={"status": "sent"}, headers=guild.headers
    )
    assert sorted(response.status_code for response in responses) == [200, 409, 409, 409, 409]


@pytest.mark.parametrize("body", [
    {}, {"status": None}, {"status": "pending"}, {"status": "rejected"}, {"status": "done"},
    {"status": "failed", "error": "x" * 1_001}, {"status": "failed", "error": "\x00"},
], ids=lambda body: str(body)[:40])
def test_a_bad_result_is_refused(guild: Guild, admin: int, body: dict):
    command = log(guild, admin)
    refused(guild.post(f"{COMMANDS}/{command['id']}/result", body), 422)
    assert listed(guild) == [command]


def test_an_unknown_command_is_not_found(guild: Guild):
    refused(finish(guild, {"id": MAX_ID}), 404, "console command")


def test_another_guilds_command_is_not_found(guild: Guild, other_guild: Guild, admin: int):
    command = log(guild, admin)
    refused(finish(other_guild, command), 404, "console command")
    assert listed(guild) == [command]


def test_a_command_without_a_result_becomes_unknown_after_a_minute(guild: Guild, admin: int):
    now = datetime.now(timezone.utc)
    log_at(guild, admin, "old", now - timedelta(seconds=70), "pending")
    log_at(guild, admin, "new", now - timedelta(seconds=30), "pending")
    assert [(found["command"], found["status"]) for found in listed(guild)] == [("new", "pending"), ("old", "unknown")]


def test_a_late_result_still_counts(guild: Guild, admin: int):
    log_at(guild, admin, "old", datetime.now(timezone.utc) - timedelta(minutes=5), "pending")
    assert ok(finish(guild, listed(guild)[0], "sent"))["status"] == "sent"
    assert listed(guild)[0]["status"] == "sent"


# ---------- The log is permanent ----------

def test_there_is_no_way_to_edit_or_delete_an_entry(guild: Guild, admin: int):
    command = log(guild, admin)
    for method in ("PUT", "PATCH", "DELETE"):
        for path in (COMMANDS, f"{COMMANDS}/{command['id']}", f"{COMMANDS}/{command['id']}/result"):
            assert guild.request(method, path, json={"command": "x"}).status_code in (404, 405)
    assert listed(guild) == [command]


@pytest.mark.parametrize("query", [
    "DELETE FROM events.console_commands WHERE id = $1",
    "UPDATE events.console_commands SET command = 'x' WHERE id = $1",
    "UPDATE events.console_commands SET command = 'x', status = 'sent' WHERE id = $1",
    "UPDATE events.console_commands SET discord_id = 1, status = 'sent' WHERE id = $1",
    "UPDATE events.console_commands SET \"time\" = now(), status = 'sent' WHERE id = $1",
    "UPDATE events.console_commands SET thorny_id = NULL, status = 'sent' WHERE id = $1",
    "UPDATE events.console_commands SET status = 'rejected' WHERE id = $1",
])
def test_the_database_keeps_an_entry_as_it_is(guild: Guild, admin: int, query: str):
    command = log(guild, admin)
    with pytest.raises(asyncpg.RaiseError, match="permanent record"):
        guild.api.sql(query, command["id"])
    assert listed(guild) == [command]


def test_the_database_keeps_a_result(guild: Guild, admin: int):
    finished = ok(finish(guild, log(guild, admin), "failed", "It broke"))
    with pytest.raises(asyncpg.RaiseError, match="permanent record"):
        guild.api.sql("UPDATE events.console_commands SET status = 'sent' WHERE id = $1", finished["id"])
    with pytest.raises(asyncpg.RaiseError, match="permanent record"):
        guild.api.sql("TRUNCATE events.console_commands")
    assert listed(guild) == [finished]


# ---------- Reading the log ----------

def test_the_log_can_be_empty(guild: Guild):
    assert ok(guild.get(COMMANDS)) == {"total": 0, "item_length": 0, "next_cursor": None, "items": []}


def test_the_log_is_read_in_pages_with_the_newest_first(guild: Guild, admin: int):
    for number in range(5):
        log(guild, admin, f"say {number}")

    pages, cursor = [], None
    while True:
        page = ok(guild.get(COMMANDS, limit=2, **({"cursor": cursor} if cursor else {})))
        assert page["total"] == 5
        pages.append([found["command"] for found in page["items"]])
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert pages == [["say 4", "say 3"], ["say 2", "say 1"], ["say 0"]]


def test_a_new_command_doesnt_move_the_next_page(guild: Guild, admin: int):
    for number in range(3):
        log(guild, admin, f"say {number}")
    cursor = ok(guild.get(COMMANDS, limit=2))["next_cursor"]
    log(guild, admin, "say new")
    assert [found["command"] for found in listed(guild, limit=2, cursor=cursor)] == ["say 0"]


def test_the_log_can_be_filtered_by_user(guild: Guild):
    (first, first_discord), (second, second_discord) = new_admin(guild), new_admin(guild)
    log(guild, first_discord, "one")
    log(guild, second_discord, "two")
    log(guild, DISCORD_ID, "three")
    assert [found["command"] for found in listed(guild, thorny_ids=first)] == ["one"]
    assert [found["command"] for found in listed(guild, thorny_ids=[first, second])] == ["two", "one"]
    assert listed(guild, thorny_ids=guild.owner) == []


@pytest.mark.parametrize("search,found", [
    ("GAMEMODE", ["/gamemode creative"]), ("%", ["say 100%"]), ("_", []), ("a", ["say 100%", "/gamemode creative"]),
])
def test_the_log_can_be_searched(guild: Guild, admin: int, search: str, found: list[str]):
    log(guild, admin, "/gamemode creative")
    log(guild, admin, "say 100%")
    assert [entry["command"] for entry in listed(guild, search=search)] == found


def test_the_log_can_be_filtered_by_time(guild: Guild, admin: int):
    noon = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    for hour in range(3):
        log_at(guild, admin, f"say {hour}", noon + timedelta(hours=hour))

    def between(**filters: datetime) -> list[str]:
        return [found["command"] for found in listed(guild, **{key: time.isoformat() for key, time in filters.items()})]

    assert between(after=noon + timedelta(hours=1)) == ["say 2", "say 1"]
    assert between(before=noon + timedelta(hours=1)) == ["say 1", "say 0"]
    assert between(after=noon + timedelta(hours=1), before=noon + timedelta(hours=1)) == ["say 1"]


def test_filters_combine(guild: Guild):
    (first, first_discord), (_, second_discord) = new_admin(guild), new_admin(guild)
    log(guild, first_discord, "say hi")
    log(guild, first_discord, "stop")
    log(guild, second_discord, "say hi")
    assert [found["thorny_id"] for found in listed(guild, thorny_ids=first, search="say")] == [first]


@pytest.mark.parametrize("filters", [
    {"limit": 0}, {"limit": 101}, {"thorny_ids": 0}, {"thorny_ids": MAX_ID + 1}, {"thorny_ids": "me"},
    {"search": "\x00"}, {"after": "yesterday"}, {"after": "2026-12-01T12:00:00"},
], ids=str)
def test_bad_filters_are_refused(guild: Guild, filters: dict):
    refused(guild.get(COMMANDS, **filters), 422)


def test_dates_in_the_wrong_order_are_refused(guild: Guild):
    refused(guild.get(COMMANDS, after="2026-12-02T00:00:00Z", before="2026-12-01T00:00:00Z"), 400)


def test_a_cursor_only_works_with_the_filters_it_was_made_for(guild: Guild, admin: int):
    for _ in range(2):
        log(guild, admin)
    cursor = ok(guild.get(COMMANDS, limit=1))["next_cursor"]
    refused(guild.get(COMMANDS, limit=1, cursor=cursor, search="say"), 400)
    refused(guild.get(COMMANDS, cursor="nonsense"), 400)


def test_another_guilds_log_cant_be_read(guild: Guild, other_guild: Guild, admin: int):
    log(guild, admin)
    assert listed(other_guild) == []
    assert ok(other_guild.get(COMMANDS))["total"] == 0


# ---------- Scopes ----------

def test_the_log_needs_its_own_scopes(guild: Guild, admin: int):
    """A token with every other scope still can't read or write the log."""
    others = [scope for scope in Scope if scope not in (Scope.SERVER_CONSOLE_READ, Scope.SERVER_CONSOLE_WRITE)]
    command = log(guild, admin)
    other = Guild(guild.api, guild.guild_id, token(guild.guild_id, others))
    refused(other.get(COMMANDS), 403)
    refused(other.post(COMMANDS, {"discord_id": admin, "command": "say hi"}), 403)
    refused(finish(other, command), 403)
    assert listed(guild) == [command]
