import asyncio
import re
import unicodedata
from typing import Optional

from opentelemetry import trace

from src.models.projects.project import ProjectDB, ProjectIn, ProjectOut, ProjectUpdate
from src.models.projects.status import StatusEnum, StatusIn, StatusOut

from src.models.users.user import UserOut
from src.models.users.profile import ProfileOut
from src.models.wiki.content import ContentIn
from src.models.wiki.page import PageDB, PageIn
from src.repositories.project import ProjectRepository
from src.repositories.user import UserRepository
from src.repositories.wiki.content import ContentRepository
from src.repositories.wiki.page import PageRepository
from src.utils.tracing import traced

PROJECT_WIKI_CATEGORY = "projects"

# A project's wiki page is published once the project is accepted
PUBLISHED_STATUSES = {StatusEnum.active, StatusEnum.completed}


def slugify(name: str) -> str:
    """The slug a project's wiki page gets from its name, e.g. "Spawn Village" -> "spawn_village" """
    normalized = unicodedata.normalize('NFKD', name)
    ascii_str = ''.join(c for c in normalized if unicodedata.category(c) != 'Mn')
    slug = re.sub(r'[^a-z0-9_]', '', ascii_str.lower().replace(' ', '_'))

    return slug or "project"


def free_slug(base: str, taken: set[str]) -> str:
    """The base slug, or the base with the first free numeric suffix"""
    if base not in taken:
        return base

    suffix = 2
    while f"{base}_{suffix}" in taken:
        suffix += 1

    return f"{base}_{suffix}"


def project_content(description: str) -> list[dict]:
    """The first version of a project's wiki page: its description as one paragraph"""
    return [{
        "type": "paragraph",
        "content": [{"type": "text", "text": description, "styles": {}}]
    }]


class ProjectService:
    def __init__(
            self,
            project_repo: ProjectRepository,
            user_repo: UserRepository,
            page_repo: PageRepository,
            content_repo: ContentRepository
    ):
        self.project_repo = project_repo
        self.user_repo = user_repo
        self.page_repo = page_repo
        self.content_repo = content_repo

    async def _to_out(self, project: ProjectDB, page: Optional[PageDB] = None) -> ProjectOut:
        owner, profile, stat, page = await asyncio.gather(
            self.user_repo.fetch(project.guild_id, project.owner_id),
            self.user_repo.fetch_profile(project.guild_id, project.owner_id),
            self.project_repo.fetch_status(project.project_id),
            self._page(project, page)
        )

        return ProjectOut(
            **project.model_dump(),
            owner=UserOut(
                **owner.model_dump(),
                profile=ProfileOut(**profile.model_dump())
            ),
            status=stat.status,
            status_since=stat.since,
            wiki_slug=page.slug,
            cover_image=page.cover_image
        )

    async def _page(self, project: ProjectDB, page: Optional[PageDB]) -> PageDB:
        return page or await self.page_repo.fetch(project.guild_id, project.page_id)

    @traced
    async def get(self, guild_id: int, project_id: int) -> ProjectOut:
        span = trace.get_current_span()
        span.set_attribute("project.id", project_id)

        project_db = await self.project_repo.fetch(guild_id, project_id)
        return await self._to_out(project_db)

    @traced
    async def get_by_page(self, page: PageDB) -> Optional[ProjectOut]:
        """The project a wiki page belongs to, if it is a project's page"""
        project_db = await self.project_repo.fetch_by_page(page.guild_id, page.page_id)
        if project_db is None:
            return None

        return await self._to_out(project_db, page)

    @traced
    async def get_all(self, guild_id: int) -> list[ProjectOut]:
        projects_db = await self.project_repo.fetch_all(guild_id)
        async with asyncio.TaskGroup() as tg:
            tasks = [tg.create_task(self._to_out(p)) for p in projects_db]

        return [t.result() for t in tasks]

    @traced
    async def new(self, guild_id: int, model: ProjectIn) -> ProjectOut:
        """Creates the project together with its (unpublished) wiki page"""
        span = trace.get_current_span()

        base_slug = slugify(model.name)
        slug = free_slug(base_slug, await self.page_repo.fetch_slugs_like(guild_id, base_slug))
        span.set_attribute("page.slug", slug)

        page_in = PageIn(
            author_id=model.owner_id,
            slug=slug,
            title=model.name,
            summary=model.description,
            category=PROJECT_WIKI_CATEGORY,
            tags=[],
            cover_image=None,
            published=False,
            locked=False,
            content=ContentIn(
                edited_by=model.owner_id,
                editor_type='blocknote',
                change_note='Created from project',
                data=project_content(model.description)
            )
        )

        async with self.project_repo.db.get_transaction() as conn:
            page_db = await self.page_repo.create(guild_id, page_in, conn)
            await self.content_repo.create(page_db.page_id, page_in.content, 0, conn)
            project_db = await self.project_repo.create(guild_id, model, page_db.page_id, conn)

        span.set_attribute("project.id", project_db.project_id)

        return await self._to_out(project_db, page_db)

    @traced
    async def update(self, guild_id: int, project_id: int, model: ProjectUpdate) -> ProjectOut:
        span = trace.get_current_span()
        span.set_attribute("project.id", project_id)

        project_db = await self.project_repo.update(guild_id, project_id, model)
        return await self._to_out(project_db)

    @traced
    async def get_status(self, guild_id: int, project_id: int) -> StatusOut:
        span = trace.get_current_span()
        span.set_attribute("project.id", project_id)

        project_db = await self.project_repo.fetch(guild_id, project_id)
        status_db = await self.project_repo.fetch_status(project_db.project_id)
        return StatusOut(**status_db.model_dump())

    @traced
    async def new_status(self, guild_id: int, project_id: int, model: StatusIn) -> StatusOut:
        span = trace.get_current_span()
        span.set_attribute("project.id", project_id)

        project_db = await self.project_repo.fetch(guild_id, project_id)
        status_db = await self.project_repo.create_status(project_db.project_id, model)

        if model.status in PUBLISHED_STATUSES:
            await self.page_repo.set_published(project_db.page_id, True)

        return StatusOut(**status_db.model_dump())
