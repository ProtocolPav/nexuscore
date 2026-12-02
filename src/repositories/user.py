from datetime import date, datetime
from typing import Any, Optional

import asyncpg
from src.dependencies.database import Database
from src.errors import AlreadyExists, NotFound
from src.models.users.profile import ProfileDB, ProfileUpdate

from src.models.users.user import UserDB, UserIn, UserUpdate, UserQuery, UserSortBy, SortOrder

# What each sort option orders by, and how to read its cursor value back.
_SORT_EXPRESSIONS: dict[UserSortBy, str] = {
    UserSortBy.thorny_id: "u.thorny_id",
    UserSortBy.username: "lower(u.username)",
    UserSortBy.gamertag: "lower(u.gamertag)",
    UserSortBy.join_date: "u.join_date",
    UserSortBy.level: "u.level",
    UserSortBy.balance: "u.balance",
    UserSortBy.last_message: "u.last_message",
    # Next upcoming birthday: this year's remaining birthdays (MMDD) first, then next year's (MMDD + 10000).
    UserSortBy.birthday: """
        CASE
            WHEN u.birthday IS NULL THEN NULL
            WHEN to_char(u.birthday, 'MMDD') >= to_char(current_date, 'MMDD') THEN to_char(u.birthday, 'MMDD')::int
            ELSE to_char(u.birthday, 'MMDD')::int + 10000
        END""",
}
_SORT_VALUE_PARSERS = {
    UserSortBy.join_date: date.fromisoformat,
    UserSortBy.last_message: datetime.fromisoformat,
}

# Profile columns, selected alongside the user so a page needs one query, not one per user.
_PROFILE_FIELDS = [name for name in ProfileDB.model_fields if name != "thorny_id"]


class _Where:
    """Builds a parameterised WHERE clause; values never go into the SQL text."""
    def __init__(self, *values: Any):
        self.clauses: list[str] = []
        self.params: list[Any] = list(values)

    def param(self, value: Any) -> str:
        self.params.append(value)
        return f"${len(self.params)}"

    def add(self, clause: str) -> None:
        self.clauses.append(clause)

    def sql(self) -> str:
        return " AND ".join(self.clauses) if self.clauses else "TRUE"


class UserRepository:
    def __init__(self, db: Database):
        self.db = db

    async def fetch(self, guild_id: int, thorny_id: int) -> UserDB:
        data = await self.db.fetchrow("""
            SELECT * FROM users.user
            WHERE guild_id = $1
            AND thorny_id = $2
        """,guild_id, thorny_id)

        if not data:
            raise NotFound("User")

        return UserDB.model_validate(dict(data))

    async def create(self, guild_id: int, model: UserIn) -> UserDB:
        try:
            data = await self.db.fetchrow("""
                WITH user_table AS (
                    INSERT INTO users.user(guild_id, user_id, username)
                    VALUES ($1, $2, $3)
                    RETURNING *
                ),
                profile_table AS (
                    INSERT INTO users.profile(thorny_id)
                    SELECT thorny_id FROM user_table
                )
                SELECT * FROM user_table
            """, guild_id, model.user_id, model.username)
        except asyncpg.UniqueViolationError:
            raise AlreadyExists("User")

        return UserDB.model_validate(dict(data))

    async def update(self, guild_id: int, thorny_id: int, model: UserUpdate) -> UserDB:
        user = await self.fetch(guild_id, thorny_id)

        updated = user.model_copy(update=model.model_dump(exclude_none=True))
        # TODO: Whitelist currently cannot be set to null.

        await self.db.execute("""
           UPDATE users.user
           SET username = $1,
               birthday = $2,
               balance = $3,
               active = $4,
               role = $5,
               patron = $6,
               level = $7,
               xp = $8,
               required_xp = $9,
               last_message = $10,
               gamertag = $11,
               whitelist = $12,
               location = $13,
               dimension = $14,
               hidden = $15,
               xuid = $16
           WHERE thorny_id = $17
        """,updated.username, updated.birthday, updated.balance,
                   updated.active, updated.role, updated.patron,
                   updated.level, updated.xp, updated.required_xp,
                   updated.last_message, updated.gamertag, updated.whitelist,
                   updated.location, updated.dimension, updated.hidden,
                   updated.xuid, updated.thorny_id)

        return updated

    async def fetch_by_gamertag(self, guild_id: int, gamertag: str) -> UserDB:
        data = await self.db.fetchrow("""
            SELECT * FROM users.user
            WHERE guild_id = $1
            AND gamertag = $2
        """,guild_id, gamertag)

        if not data:
            raise NotFound("User")

        return UserDB.model_validate(dict(data))

    async def fetch_by_whitelist(self, guild_id: int, whitelist: str) -> UserDB:
        data = await self.db.fetchrow("""
            SELECT * FROM users.user
            WHERE guild_id = $1
            AND whitelist = $2
        """,guild_id, whitelist)

        if not data:
            raise NotFound("User")

        return UserDB.model_validate(dict(data))

    async def fetch_by_discord_id(self, guild_id: int, discord_id: int) -> UserDB:
        data = await self.db.fetchrow("""
            SELECT * FROM users.user
            WHERE guild_id = $1
            AND user_id = $2
        """,guild_id, discord_id)

        if not data:
            raise NotFound("User")

        return UserDB.model_validate(dict(data))

    async def fetch_profile(self, guild_id: int, thorny_id: int) -> ProfileDB:
        data = await self.db.fetchrow("""
            SELECT * FROM users.user
            INNER JOIN users.profile ON users.user.thorny_id = users.profile.thorny_id
            WHERE guild_id = $1
            AND users.user.thorny_id = $2
        """,guild_id, thorny_id)

        if not data:
            raise NotFound("Profile")

        return ProfileDB.model_validate(dict(data))

    async def update_profile(self, guild_id: int, thorny_id: int, model: ProfileUpdate) -> ProfileDB:
        profile = await self.fetch_profile(guild_id, thorny_id)

        updated = profile.model_copy(update=model.model_dump(exclude_none=True))

        await self.db.execute("""
           UPDATE users.profile
           SET slogan = $1,
               aboutme = $2,
               lore = $3,
               character_name = $4,
               character_age = $5,
               character_race = $6,
               character_role = $7,
               character_origin = $8,
               character_beliefs = $9,
               agility = $10,
               valor = $11,
               strength = $12,
               charisma = $13,
               creativity = $14,
               ingenuity = $15
           WHERE thorny_id = $16
        """,updated.slogan, updated.aboutme, updated.lore, updated.character_name,
                   updated.character_age, updated.character_race, updated.character_role, updated.character_origin,
                   updated.character_beliefs, updated.agility, updated.valor, updated.strength, updated.charisma,
                   updated.creativity, updated.ingenuity, updated.thorny_id)

        return updated

    async def fetch_page(
            self,
            guild_id: int,
            query: UserQuery,
            after: Optional[list[Any]] = None,
    ) -> tuple[list[tuple[UserDB, ProfileDB, Any]], int]:
        """
        One page of the guild's users matching `query`, and how many match in total.

        `after` is the [sort value, thorny_id] of the last row of the previous page.
        Returns up to `limit + 1` rows (the extra one only signals a next page), each
        as (user, profile, sort value).
        """
        where = _Where(guild_id)
        where.add("u.guild_id = $1")
        self._add_filters(where, query)

        sort = _SORT_EXPRESSIONS[query.sort_by]
        desc = query.sort_order == SortOrder.desc
        direction = "DESC" if desc else "ASC"

        total = await self.db.fetchrow(f"""
            SELECT count(*) AS total
            FROM users.user u
            INNER JOIN users.profile p ON p.thorny_id = u.thorny_id
            WHERE {where.sql()}
        """, *where.params)

        page = _Where(*where.params)
        page.clauses = list(where.clauses)
        if after is not None:
            self._add_keyset(page, query.sort_by, sort, desc, after)

        profile_columns = ", ".join(f"p.{name} AS profile_{name}" for name in _PROFILE_FIELDS)
        rows = await self.db.fetch(f"""
            SELECT u.*, {profile_columns}, {sort} AS sort_value
            FROM users.user u
            INNER JOIN users.profile p ON p.thorny_id = u.thorny_id
            WHERE {page.sql()}
            ORDER BY sort_value {direction} NULLS LAST, u.thorny_id {direction}
            LIMIT {page.param(query.limit + 1)}
        """, *page.params)

        results = []
        for row in rows:
            data = dict(row)
            profile = ProfileDB.model_validate(
                {"thorny_id": data["thorny_id"], **{name: data.pop(f"profile_{name}") for name in _PROFILE_FIELDS}}
            )
            sort_value = data.pop("sort_value")
            results.append((UserDB.model_validate(data), profile, sort_value))

        return results, total["total"]

    @staticmethod
    def _add_filters(where: _Where, query: UserQuery) -> None:
        if query.search:
            escaped = query.search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = where.param(f"%{escaped}%")
            where.add(f"(u.username ILIKE {pattern} OR u.gamertag ILIKE {pattern} OR u.whitelist ILIKE {pattern})")
        if query.thorny_ids:
            where.add(f"u.thorny_id = ANY({where.param(query.thorny_ids)}::bigint[])")
        if query.user_ids:
            where.add(f"u.user_id = ANY({where.param(query.user_ids)}::bigint[])")
        if query.gamertags:
            where.add(f"lower(u.gamertag) = ANY({where.param([tag.lower() for tag in query.gamertags])}::text[])")
        if query.xuids:
            where.add(f"u.xuid = ANY({where.param(query.xuids)}::text[])")

        if query.active is not None:
            where.add(f"u.active = {where.param(query.active)}")
        if query.patron is not None:
            where.add(f"u.patron = {where.param(query.patron)}")
        if query.roles:
            where.add(f"u.role = ANY({where.param(query.roles)}::text[])")
        if query.whitelisted is not None:
            where.add("u.whitelist IS NOT NULL" if query.whitelisted else "u.whitelist IS NULL")
        if query.has_gamertag is not None:
            where.add("u.gamertag IS NOT NULL" if query.has_gamertag else "u.gamertag IS NULL")
        if query.hidden is not None:
            where.add(f"u.hidden = {where.param(query.hidden)}")

        if query.has_birthday is not None:
            where.add("u.birthday IS NOT NULL" if query.has_birthday else "u.birthday IS NULL")
        if query.birthday_month is not None:
            where.add(f"extract(month FROM u.birthday) = {where.param(query.birthday_month)}")
        if query.birthday_upcoming_days is not None:
            # Days until the next birthday, today counting as 0. Adding whole years to
            # 29 February lands on 28 February in other years, so leap-day birthdays still show.
            where.add(f"""(
                (u.birthday + make_interval(years => extract(year FROM age(current_date - 1, u.birthday))::int + 1))::date
                - current_date
            ) <= {where.param(query.birthday_upcoming_days)}""")

        if query.joined_after is not None:
            where.add(f"u.join_date >= {where.param(query.joined_after)}")
        if query.joined_before is not None:
            where.add(f"u.join_date <= {where.param(query.joined_before)}")
        if query.last_message_after is not None:
            where.add(f"u.last_message >= {where.param(query.last_message_after)}")
        if query.last_message_before is not None:
            where.add(f"u.last_message <= {where.param(query.last_message_before)}")

        if query.level_min is not None:
            where.add(f"u.level >= {where.param(query.level_min)}")
        if query.level_max is not None:
            where.add(f"u.level <= {where.param(query.level_max)}")
        if query.balance_min is not None:
            where.add(f"u.balance >= {where.param(query.balance_min)}")
        if query.balance_max is not None:
            where.add(f"u.balance <= {where.param(query.balance_max)}")

        if query.dimensions:
            where.add(f"u.dimension = ANY({where.param(query.dimensions)}::text[])")

    @staticmethod
    def _add_keyset(where: _Where, sort_by: UserSortBy, sort: str, desc: bool, after: list[Any]) -> None:
        """Rows after [sort value, thorny_id] in (sort value, thorny_id) order, with empty sort values last."""
        value, thorny_id = after
        beyond = "<" if desc else ">"
        last_id = where.param(int(thorny_id))

        if value is None:
            # Already into the rows with no sort value: carry on through them by ThornyID.
            where.add(f"({sort} IS NULL AND u.thorny_id {beyond} {last_id})")
            return

        parse = _SORT_VALUE_PARSERS.get(sort_by)
        last_value = where.param(parse(value) if parse else value)
        where.add(f"""(
            {sort} {beyond} {last_value}
            OR ({sort} = {last_value} AND u.thorny_id {beyond} {last_id})
            OR {sort} IS NULL
        )""")
