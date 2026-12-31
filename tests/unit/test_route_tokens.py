"""Every route needs a token, and the scopes an app must have to use the ones that used to be open."""
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src.dependencies.auth import get_current_client
from src.dependencies.auth.token import create_token
from src.dependencies.r2_client import get_r2_client
from src.models.auth import Scope
from src.models.relay import RelayModel
from src.routes import api_router
from src.routes.auth import auth_router

# Where a token comes from, so it can't ask for one
OPEN_ROUTES = {("POST", "/auth/token")}

RELAY_BODY = {"type": "message", "content": "Hi", "embed_title": "", "embed_content": "", "name": "Test"}
PRESIGN_BODY = {"filename": "image.png", "content_type": "image/png"}
COMMAND_BODY = {"discord_id": 1, "command": "say hi"}
ITEM_BODY = {"item_id": "minecraft:dirt", "value": 1, "max_uses": 1, "depreciation": 0.1}

# Method, path, body and the scope it needs
SCOPED_ROUTES = [
    ("POST", "/v1/images/presign", PRESIGN_BODY, Scope.GUILDS_WIKI_WRITE),
    ("POST", "/v1/relay", RELAY_BODY, Scope.GUILDS_MEMBERS_WRITE),
    ("GET", "/v1/guilds/me/users/1/playtime", None, Scope.GUILDS_MEMBERS_READ),
    ("GET", "/v1/guilds/me/users/1/interactions", None, Scope.GUILDS_MEMBERS_READ),
    ("GET", "/v1/guilds/me/worlds/items", None, Scope.GUILDS_READ),
    ("GET", "/v1/guilds/me/worlds/items/minecraft:dirt", None, Scope.GUILDS_READ),
    ("POST", "/v1/guilds/me/worlds/items", ITEM_BODY, Scope.GUILDS_WRITE),
    ("PATCH", "/v1/guilds/me/worlds/items/minecraft:dirt", {"current_uses": 1}, Scope.GUILDS_WRITE),
    ("POST", "/v1/guilds/me/console-commands", COMMAND_BODY, Scope.SERVER_CONSOLE_WRITE),
    ("POST", "/v1/guilds/me/console-commands/1/result", {"status": "sent"}, Scope.SERVER_CONSOLE_WRITE),
    ("GET", "/v1/guilds/me/console-commands", None, Scope.SERVER_CONSOLE_READ),
]


class FakeR2Client:
    def generate_presigned_url(self, **_) -> str:
        return "https://example.com/upload"


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(api_router, prefix="/v1")
    app.dependency_overrides[get_r2_client] = FakeR2Client
    return app


def _headers(scopes: list[Scope], guild_id: int | None = 1) -> dict[str, str]:
    token, _ = create_token("123e4567-e89b-42d3-a456-426655440000", "guild", guild_id, [s.value for s in scopes])
    return {"Authorization": f"Bearer {token}"}


def _asks_for_token(dependant) -> bool:
    return any(d.call is get_current_client or _asks_for_token(d) for d in dependant.dependencies)


def test_every_route_asks_for_a_token():
    routes = [route for route in _app().routes if isinstance(route, APIRoute)]
    assert routes

    open_routes = {
        (method, route.path) for route in routes for method in route.methods if not _asks_for_token(route.dependant)
    }
    assert open_routes == OPEN_ROUTES


@pytest.mark.parametrize("method,path,body,scope", SCOPED_ROUTES)
def test_needs_a_guild_token_with_the_scope(method, path, body, scope):
    client = TestClient(_app())

    assert client.request(method, path, json=body).status_code == 401

    others = [s for s in Scope if s != scope]
    response = client.request(method, path, json=body, headers=_headers(others))
    assert response.status_code == 403
    assert response.json()["detail"]["scope"] == scope.value

    response = client.request(method, path, json=body, headers=_headers([scope], guild_id=None))
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "guild_scoped_token_required"


def test_presign_and_relay_work_with_the_scope(monkeypatch):
    sent = []

    async def relay(self) -> None:
        sent.append(self.content)

    monkeypatch.setattr(RelayModel, "relay", relay)
    client = TestClient(_app())

    response = client.post("/v1/images/presign", json=PRESIGN_BODY, headers=_headers([Scope.GUILDS_WIKI_WRITE]))
    assert response.status_code == 200
    assert response.json()["upload_url"] == "https://example.com/upload"

    response = client.post("/v1/relay", json=RELAY_BODY, headers=_headers([Scope.GUILDS_MEMBERS_WRITE]))
    assert response.status_code == 201
    assert sent == ["Hi"]
