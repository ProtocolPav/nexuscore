import asyncio

from opentelemetry import trace

from src.models.users.profile import ProfileOut
from src.models.users.user import UserOut
from src.models.wiki.content import ContentOut
from src.models.wiki.page import PageDB, PageIn, PageOut, PageQuery, PageUpdate
from src.repositories.user import UserRepository
from src.repositories.wiki.content import ContentRepository
from src.repositories.wiki.page import PageRepository
from src.services.project import ProjectService
from src.utils.tracing import traced


class WikiService:
    def __init__(
            self,
            page_repo: PageRepository,
            content_repo: ContentRepository,
            user_repo: UserRepository,
            project_service: ProjectService
    ):
        self.page_repo = page_repo
        self.content_repo = content_repo
        self.user_repo = user_repo
        self.project_service = project_service

    async def _to_out(self, page: PageDB) -> PageOut:
        author_db, profile_db, content_db, project = await asyncio.gather(
            self.user_repo.fetch(page.guild_id, page.author_id),
            self.user_repo.fetch_profile(page.guild_id, page.author_id),
            self.content_repo.fetch_by_page(page.page_id),
            self.project_service.get_by_page(page)
        )

        content_editor_db, content_profile_db = await asyncio.gather(
            self.user_repo.fetch(page.guild_id, content_db.edited_by),
            self.user_repo.fetch_profile(page.guild_id, content_db.edited_by),
        )

        return PageOut(
            **page.model_dump(),
            author=UserOut(
                **author_db.model_dump(),
                profile=ProfileOut(
                    **profile_db.model_dump()
                )
            ),
            project=project,
            content=ContentOut(
                **content_db.model_dump(exclude={"edited_by"}),
                edited_by=UserOut(
                    **content_editor_db.model_dump(),
                    profile=ProfileOut(**content_profile_db.model_dump())
                ),
                data=content_db.content
            )
        )

    @traced
    async def get(self, guild_id: int, page_id: int) -> PageOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("page.id", page_id)

        page_db = await self.page_repo.fetch(guild_id, page_id)
        return await self._to_out(page_db)

    @traced
    async def get_by_slug(self, guild_id: int, slug: str) -> PageOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("page.slug", slug)

        page_db = await self.page_repo.fetch_by_slug(guild_id, slug)
        span.set_attribute("page.id", page_db.page_id)

        return await self._to_out(page_db)

    @traced
    async def get_all(self, guild_id: int, query: PageQuery) -> list[PageOut]:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)

        pages_db = await self.page_repo.fetch_all(guild_id, query)
        span.set_attribute("pages.count", len(pages_db))

        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(self._to_out(p)) for p in pages_db]

        return [t.result() for t in tasks]

    @traced
    async def new(self, guild_id: int, model: PageIn) -> PageOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("page.slug", model.slug)

        async with self.page_repo.db.get_transaction() as conn:
            page_db = await self.page_repo.create(guild_id, model, conn)
            span.set_attribute("page.id", page_db.page_id)

            await self.content_repo.create(page_db.page_id, model.content, 0, conn)

        return await self._to_out(page_db)

    @traced
    async def update(self, guild_id: int, slug: str, model: PageUpdate) -> PageOut:
        span = trace.get_current_span()
        span.set_attribute("guild.id", guild_id)
        span.set_attribute("page.slug", slug)

        async with self.page_repo.db.get_transaction() as conn:
            page_db = await self.page_repo.fetch_by_slug(guild_id, slug)
            span.set_attribute("page.id", page_db.page_id)

            content_db = await self.content_repo.fetch_by_page(page_db.page_id)
            span.set_attribute("page.current_version", content_db.version)

            page_db = await self.page_repo.update(guild_id, page_db.page_id, model, conn)

            content_updated = bool(model.content)
            span.set_attribute("page.content_updated", content_updated)

            if model.content:
                await self.content_repo.create(page_db.page_id, model.content, content_db.version, conn)

        return await self._to_out(page_db)