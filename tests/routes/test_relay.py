"""Messages from the game to Discord."""
import json

import httpx
import pytest

from src.settings import settings
from tests.helpers.api import Guild, ok, refused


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
