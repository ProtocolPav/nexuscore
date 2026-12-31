"""The guild itself."""
import pytest

from src.models.auth import Scope
from tests.helpers.api import Guild, ok, refused, token
from tests.helpers.known_bugs import XP_MULTIPLIER

GUILD = "/guilds/me"


def test_a_new_guild(guild: Guild):
    guild_id = guild.guild_id + 1_000_000
    body = {"guild_id": guild_id, "name": "New guild"}
    created = ok(guild.post("/guilds", body), 201)
    assert (created["guild_id"], created["name"], created["active"], created["channels"]) == (
        guild_id, "New guild", True, [],
    )
    assert {feature["feature"] for feature in created["features"]} == {"profile", "levels", "basic"}
    assert ok(guild.api.request("GET", GUILD, headers=token(guild_id))) == created
    refused(guild.post("/guilds", body), 409, "guild")


def test_only_an_admin_can_add_a_guild(guild: Guild):
    others = token(guild.guild_id, [scope for scope in Scope if scope != Scope.ADMIN_GUILDS])
    refused(guild.api.request("POST", "/guilds", headers=others, json={"guild_id": 1, "name": "New"}), 403)


@pytest.mark.parametrize("changes", [
    {"name": "Changed"}, {"currency_name": "gems", "currency_emoji": ":gem:"}, {"level_up_message": "Up!"},
    {"join_message": "Hi", "leave_message": "Bye"}, {"xp_multiplier": 2}, {"active": False},
], ids=lambda changes: ", ".join(changes))
def test_an_edit_only_changes_what_is_sent(guild: Guild, other_guild: Guild, changes: dict):
    before, others = ok(guild.get(GUILD)), ok(other_guild.get(GUILD))
    assert ok(guild.patch(GUILD, changes)) == {**before, **changes}
    assert ok(guild.get(GUILD)) == {**before, **changes}
    assert ok(other_guild.get(GUILD)) == others


@XP_MULTIPLIER
def test_the_xp_multiplier_can_be_a_fraction(guild: Guild):
    ok(guild.patch(GUILD, {"xp_multiplier": 1.5}))
    assert ok(guild.get(GUILD))["xp_multiplier"] == 1.5


def test_a_guild_that_doesnt_exist_is_not_found(guild: Guild):
    refused(guild.api.request("GET", GUILD, headers=token(1)), 404, "guild")


def test_channels_and_features(guild: Guild):
    guild.api.sql("INSERT INTO guilds.channels (guild_id, channel_type, channel_id) VALUES ($1, 'logs', 5)",
                  guild.guild_id)
    guild.api.sql("INSERT INTO guilds.features (guild_id, feature) VALUES ($1, 'levels')", guild.guild_id)
    whole = ok(guild.get(GUILD))
    assert ok(guild.get(f"{GUILD}/channels")) == whole["channels"] == [{"channel_type": "logs", "channel_id": 5}]
    assert ok(guild.get(f"{GUILD}/features")) == whole["features"]
    assert [feature["feature"] for feature in whole["features"]] == ["levels"]
