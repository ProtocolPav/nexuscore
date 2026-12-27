from opentelemetry import trace

from src.errors import BadRequest, NotFound
from src.models.users.interactions import InteractionSummary
from src.models.users.playtime import PlaytimeSummary
from src.models.users.profile import ProfileOut, ProfileUpdate
from src.models.users.user import UserDB, UserOut, UserIn, UserUpdate, UserQuery

from src.repositories.user import UserRepository
from src.utils.pagination import PaginatedList, decode_cursor, paginate, query_fingerprint
from src.utils.tracing import traced


class UserService:
    def __init__(self, user_repo: UserRepository):
        self.user_repo = user_repo

    async def _to_out(self, user: UserDB) -> UserOut:
        profile = await self.get_profile(user.guild_id, user.thorny_id)

        return UserOut(
            **user.model_dump(),
            profile=profile
        )

    @traced
    async def new(self, guild_id: int, model: UserIn) -> UserOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)

        usr_db = await self.user_repo.create(guild_id, model)
        span.set_attribute("user.thorny_id", usr_db.thorny_id)

        return await self._to_out(usr_db)

    @traced
    async def get(self, guild_id: int, thorny_id: int) -> UserOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        usr_db = await self.user_repo.fetch(guild_id, thorny_id)
        return await self._to_out(usr_db)

    @traced
    async def update(self, guild_id: int, thorny_id: int, model: UserUpdate) -> UserOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        usr_db = await self.user_repo.update(guild_id, thorny_id, model)
        return await self._to_out(usr_db)

    @traced
    async def lookup(
            self,
            guild_id: int,
            gamertag: str | None = None,
            whitelist: str | None = None,
            discord_id: int | None = None,
    ) -> UserOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)

        provided = sum(x is not None for x in [gamertag, whitelist, discord_id])
        if provided == 0:
            raise BadRequest('Must provide one of: gamertag, whitelist, discord_id')
        if provided > 1:
            raise BadRequest('Provide only one of: gamertag, whitelist, discord_id')

        if gamertag is not None:
            span.set_attribute("lookup.strategy", "gamertag")
            span.set_attribute("lookup.value", gamertag)
            usr_db = await self.user_repo.fetch_by_gamertag(guild_id, gamertag)
        elif whitelist is not None:
            span.set_attribute("lookup.strategy", "whitelist")
            span.set_attribute("lookup.value", whitelist)
            usr_db = await self.user_repo.fetch_by_whitelist(guild_id, whitelist)
        else:
            span.set_attribute("lookup.strategy", "discord_id")
            span.set_attribute("lookup.value", str(discord_id))
            usr_db = await self.user_repo.fetch_by_discord_id(guild_id, discord_id)

        if usr_db is None:
            raise NotFound('User')

        span.set_attribute("user.thorny_id", usr_db.thorny_id)

        return await self._to_out(usr_db)

    @traced
    async def list(self, guild_id: int, query: UserQuery) -> PaginatedList[UserOut]:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("list.sort_by", query.sort_by.value)
        span.set_attribute("list.limit", query.limit)

        for low, high, name in [
            (query.level_min, query.level_max, "level"),
            (query.balance_min, query.balance_max, "balance"),
            (query.joined_after, query.joined_before, "join date"),
            (query.last_message_after, query.last_message_before, "last message"),
        ]:
            if low is not None and high is not None and low > high:
                raise BadRequest(f"The {name} range is empty: the lower bound is above the upper bound.")

        after = None
        if query.cursor:
            after = decode_cursor(query.cursor, query_fingerprint(query))
            if len(after) != 2:
                raise BadRequest("The cursor is not valid. Start again without a cursor.")

        rows, total = await self.user_repo.fetch_page(guild_id, query, after)
        span.set_attribute("list.total", total)

        users = [UserOut(**user.model_dump(), profile=ProfileOut(**profile.model_dump())) for user, profile, _ in rows]
        sort_values = {user.thorny_id: sort_value for user, _, sort_value in rows}
        return paginate(users, query, total, lambda user: [sort_values[user.thorny_id], user.thorny_id])

    @traced
    async def get_profile(self, guild_id: int, thorny_id: int) -> ProfileOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        profile_db = await self.user_repo.fetch_profile(guild_id, thorny_id)
        return ProfileOut(**profile_db.model_dump())

    @traced
    async def update_profile(self, guild_id: int, thorny_id: int, model: ProfileUpdate) -> ProfileOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        profile_db = await self.user_repo.update_profile(guild_id, thorny_id, model)
        return ProfileOut(**profile_db.model_dump())

    @traced
    async def get_playtime(self, guild_id: int, thorny_id: int) -> PlaytimeSummary:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        # Raises a 404 when the user isn't in this guild
        await self.user_repo.fetch(guild_id, thorny_id)
        return await PlaytimeSummary.fetch(self.user_repo.db, thorny_id)

    @traced
    async def get_interactions(self, guild_id: int, thorny_id: int) -> InteractionSummary:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("user.thorny_id", thorny_id)

        # Raises a 404 when the user isn't in this guild
        await self.user_repo.fetch(guild_id, thorny_id)
        return await InteractionSummary.fetch(self.user_repo.db, thorny_id)
