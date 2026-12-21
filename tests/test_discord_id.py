from typing import Optional

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from src.models.discord import DiscordID
from src.models.guilds.channels import ChannelOut
from src.models.projects.project import ProjectUpdate
from src.models.users.user import UserIn, UserQuery

# Above 2^53, so a JavaScript number can't hold it exactly
SNOWFLAKE = 1234567890123456789


class Thread(BaseModel):
    thread_id: Optional[DiscordID] = None


def test_json_output_is_a_string():
    assert ChannelOut(channel_type="project_forum", channel_id=SNOWFLAKE).model_dump_json() \
        == '{"channel_type":"project_forum","channel_id":"1234567890123456789"}'
    assert Thread(thread_id=SNOWFLAKE).model_dump(mode="json") == {"thread_id": "1234567890123456789"}
    assert Thread().model_dump(mode="json") == {"thread_id": None}


def test_python_dump_stays_int():
    """Repositories pass model_dump() values to asyncpg, which needs an int for a bigint column"""
    assert ChannelOut(channel_type="project_forum", channel_id=SNOWFLAKE).model_dump()["channel_id"] == SNOWFLAKE


def test_accepts_int_or_string():
    assert UserIn(user_id=SNOWFLAKE, username=None).user_id == SNOWFLAKE
    assert UserIn.model_validate_json('{"user_id": "1234567890123456789", "username": null}').user_id == SNOWFLAKE
    assert ProjectUpdate(thread_id="1234567890123456789").thread_id == SNOWFLAKE
    assert UserQuery(user_ids=["1234567890123456789", SNOWFLAKE]).user_ids == [SNOWFLAKE, SNOWFLAKE]


def test_route_round_trip():
    app = FastAPI()

    @app.post("/threads")
    async def echo(body: Thread) -> Thread:
        assert body.thread_id == SNOWFLAKE
        return body

    @app.get("/lookup")
    async def lookup(discord_id: DiscordID) -> Thread:
        return Thread(thread_id=discord_id)

    client = TestClient(app)
    for sent in (SNOWFLAKE, str(SNOWFLAKE)):
        response = client.post("/threads", json={"thread_id": sent})
        assert response.status_code == 200
        assert response.text == '{"thread_id":"1234567890123456789"}'

    assert client.get("/lookup", params={"discord_id": SNOWFLAKE}).json() == {"thread_id": str(SNOWFLAKE)}
    assert client.get("/lookup", params={"discord_id": "not-an-id"}).status_code == 422


def test_openapi_outputs_strings_and_inputs_take_both():
    from src.routes import api_router

    app = FastAPI()
    app.include_router(api_router)
    schemas = app.openapi()["components"]["schemas"]

    outputs = {
        "UserOut": ["user_id", "guild_id"], "GuildOut": ["guild_id"], "ChannelOut": ["channel_id"],
        "OnlineMember": ["user_id"], "LeaderboardEntry": ["discord_id"], "WorldOut": ["guild_id"],
        "DailyTemplateOut": ["guild_id"], "ProjectOut": ["thread_id"],
    }
    for model, fields in outputs.items():
        for field in fields:
            prop = schemas[model]["properties"][field]
            types = [s["type"] for s in prop.get("anyOf", [prop])]
            assert "integer" not in types and "string" in types, (model, field, prop)

    for model, field in [("UserIn", "user_id"), ("GuildIn", "guild_id"), ("ProjectUpdate", "thread_id")]:
        types = [s["type"] for s in schemas[model]["properties"][field]["anyOf"]]
        assert "integer" in types and "string" in types, (model, field)
