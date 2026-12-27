"""The whole API on the test database, called like normal functions."""
import asyncio
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import count
from typing import Any, Optional

import httpx
from fastapi import FastAPI

from src.dependencies.auth.token import create_token
from src.dependencies.database import db
from src.models.auth import Scope
from src.routes import api_router
from src.routes.auth import auth_router

CLIENT_ID = "123e4567-e89b-42d3-a456-426655440000"

# Every guild gets new ids, so tests can't affect each other
_guild_ids = count(900_000_000)
_discord_ids = count(800_000_000)


class Api:
    def __init__(self, runner: asyncio.Runner, client: httpx.AsyncClient):
        self._runner = runner
        self._client = client

    def run(self, awaitable: Awaitable) -> Any:
        async def wait() -> Any:
            return await awaitable

        return self._runner.run(wait())

    def request(self, method: str, path: str, **options) -> httpx.Response:
        return self.run(self._client.request(method, path, **options))

    def at_once(self, times: int, method: str, path: str, **options) -> list[httpx.Response]:
        """Sends the same request several times at the same moment."""
        async def send() -> list[httpx.Response]:
            return await asyncio.gather(*[self._client.request(method, path, **options) for _ in range(times)])

        return self.run(send())

    def sql(self, query: str, *args) -> list[dict]:
        return [dict(row) for row in self.run(db.fetch(query, *args))]

    def new_guild(self) -> "Guild":
        guild_id = next(_guild_ids)
        self.sql("INSERT INTO guilds.guild (guild_id, name) VALUES ($1, 'Test')", guild_id)
        guild = Guild(self, guild_id, token(guild_id))
        guild.owner = guild.new_player("owner")
        return guild


@dataclass
class Guild:
    """A guild of its own for one test, with a token that has every scope."""
    api: Api
    guild_id: int
    headers: dict[str, str]
    # The ThornyID of its first user
    owner: int = 0

    def request(self, method: str, path: str, **options) -> httpx.Response:
        return self.api.request(method, path, headers=self.headers, **options)

    def get(self, path: str, **params) -> httpx.Response:
        return self.request("GET", path, params=params)

    def post(self, path: str, body: Optional[dict] = None, **params) -> httpx.Response:
        return self.request("POST", path, json=body, params=params)

    def patch(self, path: str, body: dict) -> httpx.Response:
        return self.request("PATCH", path, json=body)

    def delete(self, path: str, **params) -> httpx.Response:
        return self.request("DELETE", path, params=params)

    def new_player(self, username: str = "player", **fields) -> int:
        """Adds a user, and returns their ThornyID."""
        user = ok(self.post("/guilds/me/users", {"user_id": next(_discord_ids), "username": username}), 201)
        if fields:
            ok(self.patch(f"/guilds/me/users/{user['thorny_id']}", fields))
        return user["thorny_id"]


def token(guild_id: Optional[int], scopes: Optional[list[Scope]] = None) -> dict[str, str]:
    """The headers of a signed in app. It has every scope by default."""
    value, _ = create_token(CLIENT_ID, "guild", guild_id, [scope.value for scope in (scopes or Scope)])
    return {"Authorization": f"Bearer {value}"}


def ok(response: httpx.Response, status: int = 200) -> Any:
    """Checks that a request worked, and returns what it answered."""
    assert response.status_code == status, f"{response.status_code}: {response.text}"
    return response.json() if response.content else None


def refused(response: httpx.Response, status: int, resource: Optional[str] = None) -> Any:
    """Checks that a request was refused with a clear error, and returns the details."""
    assert response.status_code == status, f"{response.status_code}: {response.text}"
    detail = response.json()["detail"]
    if resource:
        assert detail["resource"] == resource
    return detail


@contextmanager
def running_api(change_app: Callable[[FastAPI], None] = lambda app: None) -> Iterator[Api]:
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(api_router)
    change_app(app)

    with asyncio.Runner() as runner:
        # Signing in uses this one directly
        runner.run(db.init_pool())
        # A crash is answered with a 500, as in the real app
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
        )
        try:
            yield Api(runner, client)
        finally:
            runner.run(client.aclose())
            runner.run(db.close_pool())
