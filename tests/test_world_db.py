"""The world borders, items and the Discord relay."""
import json

import httpx
import pytest

from src.settings import settings
from tests.helpers.api import Guild, ok, refused

pytestmark = pytest.mark.usefixtures("test_database")

WORLD = "/guilds/me/worlds"
ITEMS = f"{WORLD}/items"


# ---------- Borders ----------

@pytest.fixture
def world(guild: Guild) -> dict:
    guild.api.sql("""
        INSERT INTO server.world (guild_id, overworld_border, nether_border, end_border) VALUES ($1, 1000, 500, 250)
    """, guild.guild_id)
    return ok(guild.get(WORLD))


def test_borders(guild: Guild, world: dict):
    assert world == {"guild_id": guild.guild_id, "overworld_border": 1000, "nether_border": 500, "end_border": 250}


@pytest.mark.parametrize("changes", [{"overworld_border": 1500.5}, {"nether_border": 1, "end_border": 2}], ids=str)
def test_an_edit_only_changes_what_is_sent(guild: Guild, world: dict, changes: dict):
    assert ok(guild.patch(WORLD, changes)) == {**world, **changes}
    assert ok(guild.get(WORLD)) == {**world, **changes}


def test_a_guild_only_sees_its_own_world(guild: Guild, other_guild: Guild, world: dict):
    refused(other_guild.get(WORLD), 404, "world")
    refused(other_guild.patch(WORLD, {"end_border": 1}), 404, "world")
    assert ok(guild.get(WORLD)) == world


# ---------- Items ----------

@pytest.fixture
def item(guild: Guild) -> dict:
    guild.api.sql("DELETE FROM server.items")
    body = {"item_id": "minecraft:dirt", "value": 1.5, "max_uses": 10, "depreciation": 0.25}
    created = ok(guild.post(ITEMS, body), 201)
    assert created == {**body, "current_uses": 0}
    return created


def test_items(guild: Guild, item: dict):
    apple = ok(guild.post(ITEMS, {**item, "item_id": "minecraft:apple"}), 201)
    assert ok(guild.get(f"{ITEMS}/minecraft:dirt")) == item
    assert ok(guild.get(ITEMS)) == [apple, item]


def test_an_item_is_only_added_once(guild: Guild, item: dict):
    refused(guild.post(ITEMS, {**item, "value": 99}), 400)
    assert ok(guild.get(ITEMS)) == [item]


def test_using_an_item(guild: Guild, item: dict):
    assert ok(guild.patch(f"{ITEMS}/minecraft:dirt", {"current_uses": 3})) == {**item, "current_uses": 3}
    assert ok(guild.get(f"{ITEMS}/minecraft:dirt")) == {**item, "current_uses": 3}


def test_an_unknown_item_is_not_found(guild: Guild, item: dict):
    refused(guild.get(f"{ITEMS}/minecraft:stone"), 404, "item")
    refused(guild.patch(f"{ITEMS}/minecraft:stone", {"current_uses": 1}), 404, "item")


@pytest.mark.parametrize("fields", [{"item_id": "dirt"}, {"item_id": "Minecraft:Dirt"}, {"value": "a lot"}], ids=str)
def test_a_bad_item_is_refused(guild: Guild, item: dict, fields: dict):
    refused(guild.post(ITEMS, {**item, "item_id": "minecraft:stone", **fields}), 422)


# ---------- Relay ----------

@pytest.fixture
def sent(guild: Guild, monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """What the relay sends to Discord, which never gets there."""
    requests = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(204)

    # The relay makes its own client
    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda: real_client(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(settings, "WEBHOOK_URL", "https://discord.test/webhook")
    return requests


def relay(guild: Guild, sent: list[httpx.Request], **fields) -> dict:
    ok(guild.post("/relay", {"type": "message", "content": "Hi", "embed_title": "Title", "embed_content": "Text",
                             **fields}), 201)
    [request] = sent
    assert str(request.url) == "https://discord.test/webhook"
    return json.loads(request.content)


def test_a_chat_message_is_sent_to_discord(guild: Guild, sent: list[httpx.Request]):
    message = relay(guild, sent, content="Hi @everyone", name="Steve")
    assert (message["username"], message["content"], message["embeds"]) == ("Steve", "Hi @everyone", [])
    # Nobody gets a ping from the game
    assert message["allowed_mentions"] == {"parse": []}


@pytest.mark.parametrize("kind", ["start", "stop", "crash", "join", "leave", "other"])
def test_other_messages_are_an_embed(guild: Guild, sent: list[httpx.Request], kind: str):
    message = relay(guild, sent, type=kind)
    [embed] = message["embeds"]
    assert (message["username"], embed["title"], embed["description"]) == ("Server", "Title", "Text")
    assert embed["color"]


def test_an_unknown_kind_of_message_is_refused(guild: Guild, sent: list[httpx.Request]):
    refused(guild.post("/relay", {"type": "ad", "content": "", "embed_title": "", "embed_content": ""}), 422)
    assert sent == []
