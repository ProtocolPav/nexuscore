"""
Rollback queries against a real, migrated database. Skipped unless the DATABASE_*
environment variables point at one. Uses its own guild and players, removed afterwards.
"""
import asyncio
from datetime import date

import pytest

from src.dependencies.database import Database
from src.repositories.rollback import RollbackRepository
from src.utils.rollback import year_window

GUILD_ID = 987654321


async def _connect() -> Database | None:
    database = Database()
    try:
        await asyncio.wait_for(database.init_pool(), timeout=3)
    except Exception:
        return None

    return database


async def _clean(database: Database) -> None:
    for table in ("events.connections", "events.interactions"):
        await database.execute(f"""
            DELETE FROM {table}
            WHERE thorny_id IN (SELECT thorny_id FROM users."user" WHERE guild_id = $1)
        """, GUILD_ID)
    await database.execute('DELETE FROM users."user" WHERE guild_id = $1', GUILD_ID)
    await database.execute("DELETE FROM guilds.guild WHERE guild_id = $1", GUILD_ID)


async def _with_player(test) -> None:
    database = await _connect()
    if database is None:
        pytest.skip("No database available")

    try:
        await _clean(database)
        await database.execute("INSERT INTO guilds.guild (guild_id, name) VALUES ($1, 'Test')", GUILD_ID)
        thorny_id = await database.fetchval("""
            INSERT INTO users."user" (user_id, guild_id, username) VALUES (1, $1, 'test')
            RETURNING thorny_id
        """, GUILD_ID)

        await test(database, RollbackRepository(database), thorny_id)
    finally:
        await _clean(database)
        await database.close_pool()


async def _connections(database: Database, thorny_id: int, events: list[tuple[str, str]]) -> None:
    for time, kind in events:
        await database.execute("""
            INSERT INTO events.connections ("time", type, thorny_id) VALUES ($1::text::timestamptz, $2, $3)
        """, time, kind, thorny_id)


def test_lost_disconnect_counts_at_most_a_day():
    async def test(database: Database, repo: RollbackRepository, thorny_id: int) -> None:
        # The first connect lost its disconnect; the second session lasted an hour
        await _connections(database, thorny_id, [
            ("2026-03-10 10:00+00", "connect"),
            ("2026-03-20 10:00+00", "connect"),
            ("2026-03-20 11:00+00", "disconnect"),
        ])

        start, end = year_window(2026, date(2026, 12, 18))
        args = (GUILD_ID, start, end, thorny_id)

        metrics = (await repo.fetch_metrics(*args))[0]
        assert metrics.playtime == 25 * 3600

        sessions, longest = await repo.fetch_session_stats(*args)
        assert sessions == 2
        assert longest.seconds == 24 * 3600

        daily = await repo.fetch_daily_seconds(*args)
        assert daily == {"2026-03-10": 14 * 3600, "2026-03-11": 10 * 3600, "2026-03-20": 3600}

    asyncio.run(_with_player(test))


def test_sessions_are_clipped_to_the_window():
    async def test(database: Database, repo: RollbackRepository, thorny_id: int) -> None:
        await _connections(database, thorny_id, [
            ("2025-12-31 23:00+00", "connect"),
            ("2026-01-01 01:00+00", "disconnect"),
            ("2026-12-18 23:00+00", "connect"),
            ("2026-12-19 01:00+00", "disconnect"),
        ])

        start, end = year_window(2026, date(2026, 12, 18))
        metrics = (await repo.fetch_metrics(GUILD_ID, start, end, thorny_id))[0]
        assert metrics.playtime == 2 * 3600

    asyncio.run(_with_player(test))


def test_other_players_come_with_their_xuid():
    async def test(database: Database, repo: RollbackRepository, thorny_id: int) -> None:
        rival = await database.fetchval("""
            INSERT INTO users."user" (user_id, guild_id, username, gamertag, xuid)
            VALUES (2, $1, 'rival', 'Jackson LLL', '2535400000000001')
            RETURNING thorny_id
        """, GUILD_ID)
        await _connections(database, thorny_id, [("2026-05-01 10:00+00", "connect"), ("2026-05-01 12:00+00", "disconnect")])
        await _connections(database, rival, [("2026-05-01 11:00+00", "connect"), ("2026-05-01 13:00+00", "disconnect")])
        for cause in ("jackson lll", "Jackson LLL", "zombie"):
            await database.execute("""
                INSERT INTO events.interactions ("time", type, reference, thorny_id)
                VALUES ('2026-05-01 11:30+00', 'die', $1, $2)
            """, cause, thorny_id)

        start, end = year_window(2026, date(2026, 12, 18))
        args = (GUILD_ID, start, end, thorny_id)

        crew = await repo.fetch_crew(*args)
        assert [(mate.gamertag, mate.xuid, mate.overlap_seconds) for mate in crew] == [("Jackson LLL", "2535400000000001", 3600)]

        causes = {cause.cause: cause.xuid for cause in await repo.fetch_death_causes(*args)}
        assert causes == {"Jackson LLL": "2535400000000001", "jackson lll": "2535400000000001", "zombie": None}

    asyncio.run(_with_player(test))
