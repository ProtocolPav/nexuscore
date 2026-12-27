"""Getting a token with a key, and what a token can be used for."""
import base64
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
import jwt
import pytest

from src.models.auth import Scope
from src.settings import settings
from tests.helpers.api import CLIENT_ID, Api, Guild, ok, refused, token
from tests.helpers.known_bugs import UNKNOWN_IDS, WRONG_INPUT

READ, WRITE = Scope.GUILDS_READ.value, Scope.GUILDS_WRITE.value


@pytest.fixture
def client(guild: Guild) -> dict:
    """A new app of the guild that can only read and write the guild itself."""
    body = {"client_name": "Test app", "guild_id": guild.guild_id, "scopes": [READ, WRITE]}
    return ok(guild.post("/auth/clients", body), 201)


def sign_in(api: Api, client: dict, headers: Optional[dict] = None, **fields) -> httpx.Response:
    form = {"client_id": client["client_id"], "client_secret": client["client_secret"], **fields}
    return api.request("POST", "/auth/token", data=form, headers=headers)


def bearer(answer: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {answer['access_token']}"}


def basic(client_id: str, secret: str) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"{client_id}:{secret}".encode()).decode()}


# ---------- Getting a token ----------

def test_a_key_gives_a_token_that_works(api: Api, guild: Guild, client: dict):
    answer = ok(sign_in(api, client))
    assert (answer["token_type"], answer["expires_in"]) == ("bearer", settings.TOKEN_TTL_SECONDS)
    assert set(answer["scope"]) == {READ, WRITE}
    assert ok(api.request("GET", "/guilds/me", headers=bearer(answer)))["guild_id"] == guild.guild_id
    refused(api.request("GET", "/guilds/me/quests", headers=bearer(answer)), 403)


def test_the_key_can_be_sent_as_basic_auth(api: Api, guild: Guild, client: dict):
    headers = basic(client["client_id"], client["client_secret"])
    answer = ok(api.request("POST", "/auth/token", headers=headers))
    assert ok(api.request("GET", "/guilds/me", headers=bearer(answer)))["guild_id"] == guild.guild_id


def test_basic_auth_wins_from_the_form(api: Api, client: dict):
    refused(sign_in(api, client, headers=basic(client["client_id"], "wrong")), 401)


@pytest.mark.parametrize("scope,given", [
    (READ, {READ}),
    (f"{READ} {WRITE}", {READ, WRITE}),
    # It can't get more than the key has
    (f"{READ} {Scope.ADMIN_CLIENTS.value}", {READ}),
    (Scope.ADMIN_CLIENTS.value, set()),
], ids=["one", "both", "one too many", "none of its own"])
def test_a_token_can_have_fewer_scopes(api: Api, client: dict, scope: str, given: set[str]):
    assert set(ok(sign_in(api, client, scope=scope))["scope"]) == given


def test_an_app_cant_get_a_token_for_another_guild(api: Api, guild: Guild, other_guild: Guild, client: dict):
    answer = ok(sign_in(api, client, guild_id=other_guild.guild_id))
    assert ok(api.request("GET", "/guilds/me", headers=bearer(answer)))["guild_id"] == guild.guild_id


def test_a_master_key_can_get_a_token_for_every_guild(api: Api, guild: Guild, other_guild: Guild, client: dict):
    api.sql("UPDATE auth.clients SET tier = 'master', guild_id = NULL WHERE client_id = $1::uuid", client["client_id"])
    for wanted in (guild, other_guild):
        answer = ok(sign_in(api, client, guild_id=wanted.guild_id))
        assert ok(api.request("GET", "/guilds/me", headers=bearer(answer)))["guild_id"] == wanted.guild_id
    detail = refused(api.request("GET", "/guilds/me", headers=bearer(ok(sign_in(api, client)))), 403)
    assert detail["error"] == "guild_scoped_token_required"


@pytest.mark.parametrize("fields", [
    {"client_secret": "wrong"}, {"client_id": CLIENT_ID}, {"client_secret": ""}, {"client_id": ""},
    pytest.param({"client_id": "me"}, marks=WRONG_INPUT),
], ids=["wrong secret", "unknown client", "no secret", "no client", "client id isn't a UUID"])
def test_a_wrong_key_is_refused(api: Api, client: dict, fields: dict):
    assert refused(sign_in(api, client, **fields), 401)["error"] == "invalid_credentials"


@pytest.mark.parametrize("header", ["Basic nonsense!", "Basic " + base64.b64encode(b"no-colon").decode()],
                         ids=["not base64", "no colon"])
def test_broken_basic_auth_is_refused(api: Api, header: str):
    refused(api.request("POST", "/auth/token", headers={"Authorization": header}), 401)


def test_a_key_that_was_turned_off_is_refused(api: Api, client: dict):
    api.sql("UPDATE auth.clients SET is_active = false WHERE client_id = $1::uuid", client["client_id"])
    refused(sign_in(api, client), 401)


# ---------- Using a token ----------

def made_token(secret: Optional[str] = None, expires_in: int = 60, leave_out: str = "", **fields) -> dict[str, str]:
    now = datetime.now(timezone.utc)
    payload = {"sub": CLIENT_ID, "tier": "guild", "guild_id": 1, "scopes": [READ], "iat": now,
               "exp": now + timedelta(seconds=expires_in), **fields}
    payload.pop(leave_out, None)
    value = jwt.encode(payload, secret or settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return {"Authorization": f"Bearer {value}"}


def test_an_expired_token_is_refused(api: Api):
    assert refused(api.request("GET", "/guilds/me", headers=made_token(expires_in=-1)), 401)["error"] == "token_expired"


def check_not_signed_in(api: Api, headers: dict[str, str]) -> None:
    response = api.request("GET", "/guilds/me", headers=headers)
    assert refused(response, 401)["error"] == "invalid_credentials"
    assert response.headers["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer nonsense"}, {"Authorization": "Bearer "}, {"Authorization": "Token abc"},
], ids=["no token", "nonsense", "empty", "other kind"])
def test_a_request_without_a_real_token_is_refused(api: Api, headers: dict[str, str]):
    check_not_signed_in(api, headers)


# The token is made in the test, because it could expire while other tests run
@pytest.mark.parametrize("changes", [
    {"secret": "another-secret-that-is-long-enough-to-use"}, {"leave_out": "exp"}, {"leave_out": "scopes"},
    {"sub": "me"}, {"scopes": ["everything"]},
], ids=["signed by someone else", "never expires", "no scopes", "client isn't a UUID", "unknown scope"])
def test_a_bad_token_is_refused(api: Api, changes: dict):
    check_not_signed_in(api, made_token(**changes))


def test_an_unsigned_token_is_refused(api: Api, guild: Guild):
    now = int(datetime.now(timezone.utc).timestamp())
    value = jwt.encode({"sub": CLIENT_ID, "tier": "guild", "guild_id": guild.guild_id, "scopes": [READ], "iat": now,
                        "exp": now + 60}, None, algorithm="none")
    refused(api.request("GET", "/guilds/me", headers={"Authorization": f"Bearer {value}"}), 401)


# ---------- Registering an app ----------

def test_the_secret_is_never_saved(api: Api, client: dict):
    [row] = api.sql("SELECT * FROM auth.clients WHERE client_id = $1::uuid", client["client_id"])
    assert client["client_secret"] not in str(row)
    assert (row["tier"], row["is_active"]) == ("guild", True)


def test_only_an_admin_can_register_an_app(guild: Guild):
    others = token(guild.guild_id, [scope for scope in Scope if scope != Scope.ADMIN_CLIENTS])
    body = {"client_name": "Test app", "guild_id": guild.guild_id, "scopes": [READ]}
    refused(guild.api.request("POST", "/auth/clients", headers=others, json=body), 403)


def test_an_unknown_scope_is_refused(guild: Guild):
    body = {"client_name": "Test app", "guild_id": guild.guild_id, "scopes": ["everything"]}
    refused(guild.post("/auth/clients", body), 422)


@UNKNOWN_IDS
def test_an_app_needs_a_guild_that_exists(guild: Guild):
    refused(guild.post("/auth/clients", {"client_name": "Test app", "guild_id": 1, "scopes": [READ]}), 400)
