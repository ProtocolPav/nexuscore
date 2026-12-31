"""The fixtures of `uv run reset-db`, loaded into a new database of their own."""
import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Iterator
from typing import Any

import httpx
import pytest
from dev_tools import database
from dev_tools.fixtures.activity import ONLINE
from dev_tools.fixtures.clients import CLIENTS, Client
from dev_tools.fixtures.console_commands import COMMANDS
from dev_tools.fixtures.dailies import DAYS as DAILY_DAYS, TEMPLATES
from dev_tools.fixtures.guilds import GUILD_ID, OTHER_GUILD_ID
from dev_tools.fixtures.players import PAVEL_DISCORD_ID, PAVEL_THORNY_ID, PLAYERS
from dev_tools.fixtures.projects import PINS, PROJECTS
from dev_tools.fixtures.quests import QUESTS
from dev_tools.fixtures.wiki import FOLDER
from dev_tools.reset import build
from fastapi import FastAPI

from src.dependencies.database import db
from src.routes import api_router
from src.routes.auth import auth_router
from src.settings import settings


@pytest.fixture(scope="module", autouse=True)
def fixtures_database(test_database: None) -> Iterator[None]:
    original = settings.DATABASE_NAME
    name = f"{original.removesuffix('_test')}_fixtures_test"
    try:
        build(name)
        yield
    finally:
        settings.DATABASE_NAME = original
        database.delete(name)


def _with_api(test: Callable[[httpx.AsyncClient], Awaitable[None]]) -> None:
    async def run() -> None:
        app = FastAPI()
        app.include_router(auth_router)
        app.include_router(api_router)
        # Signing in uses this one directly
        await db.init_pool()
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
                await test(api)
        finally:
            await db.close_pool()

    asyncio.run(run())


async def _sign_in(api: httpx.AsyncClient, client: Client, guild_id: int) -> dict[str, str]:
    response = await api.post("/auth/token", data={
        "client_id": client.client_id, "client_secret": client.secret, "guild_id": str(guild_id),
    })
    assert response.status_code == 200, response.text
    assert set(response.json()["scope"]) == {scope.value for scope in client.scopes}
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _client(name: str) -> Client:
    return next(client for client in CLIENTS if client.name == name)


@pytest.mark.parametrize("client", CLIENTS, ids=lambda client: client.name)
def test_every_key_can_sign_in(client: Client):
    async def test(api: httpx.AsyncClient) -> None:
        guild_id = client.guild_id or GUILD_ID
        guild = await api.get("/guilds/me", headers=await _sign_in(api, client, guild_id))
        assert guild.status_code == 200, guild.text
        assert guild.json()["guild_id"] == guild_id

    _with_api(test)


def test_pavel_is_always_the_same_user():
    async def test(api: httpx.AsyncClient) -> None:
        headers = await _sign_in(api, _client("Everthorn Site"), GUILD_ID)
        for lookup in ({"discord_id": PAVEL_DISCORD_ID}, {"gamertag": "ProtocolPav"}, {"whitelist": "ProtocolPav"}):
            response = await api.get("/guilds/me/users/lookup", params=lookup, headers=headers)
            assert response.status_code == 200, response.text
            user = response.json()
            assert (user["thorny_id"], user["user_id"]) == (PAVEL_THORNY_ID, PAVEL_DISCORD_ID)
            assert user["birthday"] is None

    _with_api(test)


@pytest.mark.parametrize("guild_id", [GUILD_ID, OTHER_GUILD_ID])
def test_a_guild_only_has_its_own_players(guild_id: int):
    async def test(api: httpx.AsyncClient) -> None:
        headers = await _sign_in(api, _client("Master Client"), guild_id)
        found = set()
        for active in (True, False):
            response = await api.get("/guilds/me/users", params={"active": active, "limit": 100}, headers=headers)
            assert response.status_code == 200, response.text
            found |= {user["thorny_id"] for user in response.json()["items"]}
        assert found == {player.thorny_id for player in PLAYERS if player.guild_id == guild_id}

    _with_api(test)


def test_there_is_a_year_of_activity():
    async def test(api: httpx.AsyncClient) -> None:
        headers = await _sign_in(api, _client("Master Client"), GUILD_ID)

        response = await api.get("/guilds/me/playtime", headers=headers)
        assert response.status_code == 200, response.text
        # The first and last of the 13 months can have only just begun or ended
        assert all(month["total"] > 0 for month in response.json()["monthly_playtime"][1:12])

        response = await api.get("/guilds/me/online", headers=headers)
        assert response.status_code == 200, response.text
        players = {player.thorny_id for player in PLAYERS if player.guild_id == GUILD_ID}
        assert {member["thorny_id"] for member in response.json()} == players & set(ONLINE)

        for kind in ("mine", "place", "use", "kill", "die"):
            response = await api.get(
                "/guilds/me/interactions", params={"interaction_types": kind, "thorny_ids": PAVEL_THORNY_ID},
                headers=headers,
            )
            assert response.status_code == 200, response.text
            assert response.json()

    _with_api(test)


def test_there_are_console_commands_of_every_kind():
    async def test(api: httpx.AsyncClient) -> None:
        found = []
        for guild_id in (GUILD_ID, OTHER_GUILD_ID):
            headers = await _sign_in(api, _client("Master Client"), guild_id)
            response = await api.get("/guilds/me/console-commands", headers=headers)
            assert response.status_code == 200, response.text
            found += response.json()["items"]
        assert len(found) == len(COMMANDS)
        # The one that never got a result is shown as unknown by now
        assert {command["status"] for command in found} == {"sent", "rejected", "failed", "unknown"}

    _with_api(test)


def test_there_are_quests_of_every_kind():
    async def test(api: httpx.AsyncClient) -> None:
        headers = await _sign_in(api, _client("Master Client"), GUILD_ID)

        async def get(path: str, **params: str | int | bool) -> Any:
            response = await api.get(f"/guilds/me/quests{path}", params=params, headers=headers)
            assert response.status_code == 200, response.text
            return response.json()

        quests = await get("", exclude_quest_types="daily")
        assert {quest["title"] for quest in quests} == {quest.title for quest in QUESTS if quest.guild_id == GUILD_ID}
        for filters in ("active", "future", "past"):
            assert await get("", exclude_quest_types="daily", **{filters: True})
        for quest in quests:
            await get(f"/{quest['quest_id']}/statistics")

        assert len(await get("", quest_types="daily")) == DAILY_DAYS
        assert len(await get("/daily/templates")) == len(TEMPLATES)

        # Pavel has done a bit of everything, and is in the middle of a quest
        progress = await get(f"/progress/user/{PAVEL_THORNY_ID}")
        assert {quest["status"] for quest in progress} == {"active", "completed", "failed", "abandoned"}
        assert (await get(f"/progress/user/{PAVEL_THORNY_ID}/active"))["start_time"]

    _with_api(test)


def test_there_are_wiki_pages_projects_and_pins():
    async def test(api: httpx.AsyncClient) -> None:
        headers = await _sign_in(api, _client("Master Client"), GUILD_ID)

        async def get(path: str, **params: str | int | bool) -> Any:
            response = await api.get(path, params=params, headers=headers)
            assert response.status_code == 200, response.text
            return response.json()

        projects = await get("/guilds/me/projects")
        assert {project["name"] for project in projects} == {
            project.name for project in PROJECTS if project.guild_id == GUILD_ID
        }
        assert {project["status"] for project in projects} == {"ongoing", "abandoned", "pending", "completed"}
        assert len(await get("/pins")) == len(PINS)

        pages = {page["slug"]: page for page in await get("/guilds/me/wiki", page_size=100)}
        assert set(pages) == {path.stem for path in FOLDER.glob("*.md")} | {project["wiki_slug"] for project in projects}
        assert {page["published"] for page in pages.values()} == {True, False}

        # Links between the pages work
        for slug in pages:
            page = await get(f"/guilds/me/wiki/{slug}")
            for linked in re.findall(r'"/wiki/([^"]+)"', json.dumps(page["content"]["data"])):
                assert linked in pages, f"{slug} links to {linked}, which doesn't exist"

    _with_api(test)


def test_new_users_get_a_free_id():
    async def test(api: httpx.AsyncClient) -> None:
        headers = await _sign_in(api, _client("Thorny"), GUILD_ID)
        response = await api.post("/guilds/me/users", json={"user_id": 1, "username": "new"}, headers=headers)
        assert response.status_code == 201, response.text
        assert response.json()["thorny_id"] > PAVEL_THORNY_ID

    _with_api(test)
