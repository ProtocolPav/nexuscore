"""
One guild can't read or change another guild's things, against a real, migrated database.
Skipped unless the DATABASE_* environment variables point at one. Uses its own guilds,
removed afterwards.
"""
import asyncio
from dataclasses import dataclass

import httpx
import pytest
from fastapi import FastAPI

from src.dependencies.auth.token import create_token
from src.dependencies.database import Database, get_db
from src.models.auth import Scope
from src.routes import api_router

GUILD_ID = 987654322
OTHER_GUILD_ID = 987654323
GUILD_IDS = [GUILD_ID, OTHER_GUILD_ID]

REWARD = {"balance": 10, "item": None, "count": None, "display_name": None, "item_metadata": []}

OBJECTIVE = {
    "description": "Kill it",
    "order_index": 0,
    "objective_type": "kill",
    "logic": "and",
    "targets": [{
        "target_uuid": "123e4567-e89b-42d3-a456-426655440000",
        "target_type": "kill",
        "count": 1,
        "entity": "minecraft:zombie",
    }],
    "customizations": {},
    "rewards": [REWARD],
}


@dataclass
class Guild:
    client: httpx.AsyncClient
    thorny_id: int
    quest: dict

    @property
    def objective_id(self) -> int:
        return self.quest["objectives"][0]["objective_id"]

    @property
    def reward_id(self) -> int:
        return self.quest["objectives"][0]["rewards"][0]["reward_id"]

    async def edit(self, objectives: list[dict], **fields) -> httpx.Response:
        return await self.client.patch(
            f"/guilds/me/quests/{self.quest['quest_id']}", json={"objectives": objectives, **fields}
        )


async def _clean(database: Database) -> None:
    quests = "SELECT quest_id FROM quests_v3.quest WHERE guild_id = ANY($1::bigint[])"
    users = 'SELECT thorny_id FROM users."user" WHERE guild_id = ANY($1::bigint[])'
    for query in (
        f"DELETE FROM quests_v3.reward WHERE quest_id IN ({quests})",
        f"DELETE FROM quests_v3.objective WHERE quest_id IN ({quests})",
        "DELETE FROM quests_v3.quest WHERE guild_id = ANY($1::bigint[])",
        f"DELETE FROM events.connections WHERE thorny_id IN ({users})",
        f"DELETE FROM events.interactions WHERE thorny_id IN ({users})",
        f"DELETE FROM users.profile WHERE thorny_id IN ({users})",
        'DELETE FROM users."user" WHERE guild_id = ANY($1::bigint[])',
        "DELETE FROM guilds.guild WHERE guild_id = ANY($1::bigint[])",
    ):
        await database.execute(query, GUILD_IDS)


async def _guild(database: Database, app: FastAPI, guild_id: int) -> Guild:
    token, _ = create_token("123e4567-e89b-42d3-a456-426655440000", "guild", guild_id, [s.value for s in Scope])
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"Authorization": f"Bearer {token}"}
    )

    await database.execute("INSERT INTO guilds.guild (guild_id, name) VALUES ($1, 'Test')", guild_id)
    user = await client.post("/guilds/me/users", json={"user_id": guild_id, "username": "test"})
    assert user.status_code == 201, user.text
    thorny_id = user.json()["thorny_id"]

    quest = await client.post("/guilds/me/quests", json={
        "start_time": "2026-01-01T00:00:00Z",
        "end_time": "2026-02-01T00:00:00Z",
        "title": "Test quest",
        "description": "A quest",
        "tags": [],
        "quest_type": "side",
        "created_by": thorny_id,
        "objectives": [OBJECTIVE],
    })
    assert quest.status_code == 201, quest.text

    return Guild(client, thorny_id, quest.json())


async def _with_guilds(test) -> None:
    database = Database()
    try:
        await asyncio.wait_for(database.init_pool(), timeout=3)
    except Exception:
        pytest.skip("No database available")

    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_db] = lambda: database

    guilds: list[Guild] = []
    try:
        await _clean(database)
        for guild_id in GUILD_IDS:
            guilds.append(await _guild(database, app, guild_id))

        await test(database, *guilds)
    finally:
        for guild in guilds:
            await guild.client.aclose()
        await _clean(database)
        await database.close_pool()


async def _quest_tables(database: Database) -> list[list[dict]]:
    """Everything stored about both guilds' quests."""
    return [
        [dict(row) for row in await database.fetch(f"""
            SELECT t.* FROM quests_v3.{table} t
            WHERE t.quest_id IN (SELECT quest_id FROM quests_v3.quest WHERE guild_id = ANY($1::bigint[]))
            ORDER BY t.{table}_id
        """, GUILD_IDS)]
        for table in ("quest", "objective", "reward")
    ]


def test_another_guilds_objectives_and_rewards_cannot_be_edited():
    async def test(database: Database, mine: Guild, other: Guild) -> None:
        before = await _quest_tables(database)

        for objectives, resource in [
            # Change the other guild's reward, through its own objective
            ([{"objective_id": other.objective_id, "rewards": [{"reward_id": other.reward_id, "balance": 999}]}],
             "objective"),
            # Add a reward to the other guild's objective
            ([{"objective_id": other.objective_id, "rewards": [{"balance": 999}]}], "objective"),
            # Change the other guild's reward, through my objective
            ([{"objective_id": mine.objective_id, "rewards": [{"reward_id": other.reward_id, "balance": 999}]}],
             "reward"),
            # The first objective is fine, but nothing of it may be saved either
            ([{"objective_id": mine.objective_id, "description": "Changed"}, OBJECTIVE,
              {"objective_id": other.objective_id}], "objective"),
        ]:
            response = await mine.edit(objectives, title="Changed")
            assert response.status_code == 404, response.text
            assert response.json()["detail"]["resource"] == resource
            assert await _quest_tables(database) == before

    asyncio.run(_with_guilds(test))


def test_a_reward_must_belong_to_the_objective_it_is_sent_with():
    async def test(database: Database, mine: Guild, other: Guild) -> None:
        added = await mine.edit([{**OBJECTIVE, "order_index": 1}])
        assert added.status_code == 200, added.text
        second = added.json()["objectives"][1]
        before = await _quest_tables(database)

        for objective in ({"objective_id": second["objective_id"]}, OBJECTIVE):
            response = await mine.edit([{**objective, "rewards": [{"reward_id": mine.reward_id, "balance": 999}]}])
            assert response.status_code == 404, response.text
            assert response.json()["detail"]["resource"] == "reward"
            assert await _quest_tables(database) == before

    asyncio.run(_with_guilds(test))


def test_a_guilds_own_quest_can_still_be_edited():
    async def test(database: Database, mine: Guild, other: Guild) -> None:
        response = await mine.edit([
            {"objective_id": mine.objective_id, "description": "Changed",
             "rewards": [{"reward_id": mine.reward_id, "balance": 20}, {**REWARD, "balance": 30}]},
            {**OBJECTIVE, "order_index": 1},
        ])
        assert response.status_code == 200, response.text

        first, second = response.json()["objectives"]
        assert (first["objective_id"], first["description"]) == (mine.objective_id, "Changed")
        assert [reward["balance"] for reward in first["rewards"]] == [20, 30]
        assert [reward["balance"] for reward in second["rewards"]] == [10]

    asyncio.run(_with_guilds(test))


def test_playtime_and_interactions_are_only_for_the_guilds_own_users():
    async def test(database: Database, mine: Guild, other: Guild) -> None:
        for time, kind in (("2026-03-10 10:00+00", "connect"), ("2026-03-10 11:00+00", "disconnect")):
            await database.execute("""
                INSERT INTO events.connections ("time", type, thorny_id) VALUES ($1::text::timestamptz, $2, $3)
            """, time, kind, other.thorny_id)
        for kind in ("mine", "place", "kill", "die", "use"):
            await database.execute("""
                INSERT INTO events.interactions ("time", type, reference, thorny_id)
                VALUES ('2026-03-10 10:30+00', $1, 'minecraft:test', $2)
            """, kind, other.thorny_id)

        for path in ("playtime", "interactions"):
            url = f"/guilds/me/users/{other.thorny_id}/{path}"

            response = await mine.client.get(url)
            assert response.status_code == 404
            assert response.json()["detail"]["resource"] == "user"

            response = await other.client.get(url)
            assert response.status_code == 200, response.text

        playtime = await other.client.get(f"/guilds/me/users/{other.thorny_id}/playtime")
        assert playtime.json()["total"] == 3600

    asyncio.run(_with_guilds(test))
