from typing import Optional

from asyncpg.pool import PoolConnectionProxy

from src.dependencies.database import Database
from src.errors import NotFound

from src.models.projects.project import ProjectDB, ProjectIn, ProjectUpdate
from src.models.projects.status import StatusDB, StatusEnum, StatusIn


class ProjectRepository:
    def __init__(self, db: Database):
        self.db = db

    async def fetch(self, guild_id: int, project_id: int) -> ProjectDB:
        data = await self.db.fetchrow("""
            SELECT * FROM projects.project p
            WHERE p.project_id = $1
            AND p.guild_id = $2
        """, project_id, guild_id)

        if not data:
            raise NotFound("Project")

        return ProjectDB.model_validate(dict(data))

    async def fetch_by_page(self, guild_id: int, page_id: int) -> Optional[ProjectDB]:
        data = await self.db.fetchrow("""
            SELECT * FROM projects.project p
            WHERE p.page_id = $1
            AND p.guild_id = $2
        """, page_id, guild_id)

        return ProjectDB.model_validate(dict(data)) if data else None

    async def fetch_all(self, guild_id: int) -> list[ProjectDB]:
        data = await self.db.fetch("""
            SELECT * FROM projects.project p
            WHERE p.guild_id = $1
            ORDER BY p.project_id
        """, guild_id)

        if not data:
            raise NotFound("Projects")

        return [ProjectDB.model_validate(dict(row)) for row in data]

    @staticmethod
    async def create(guild_id: int, model: ProjectIn, page_id: int, conn: PoolConnectionProxy) -> ProjectDB:
        data = await conn.fetchrow("""
            INSERT INTO projects.project(
                guild_id,
                name,
                description,
                coordinates,
                owner_id,
                dimension,
                pin_id,
                page_id
            )
            VALUES($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING *
        """, guild_id, model.name, model.description, model.coordinates, model.owner_id, model.dimension,
            model.pin_id, page_id)

        await conn.execute("""
            INSERT INTO projects.members(project_id, user_id)
            VALUES ($1, $2)
        """, data['project_id'], model.owner_id)

        await conn.execute("""
            INSERT INTO projects.status(project_id, status)
            VALUES ($1, $2)
        """, data['project_id'], StatusEnum.pending.value)

        return ProjectDB.model_validate(dict(data))

    async def update(self, guild_id: int, project_id: int, model: ProjectUpdate) -> ProjectDB:
        project = await self.fetch(guild_id, project_id)

        updated = project.model_copy(update=model.model_dump(exclude_none=True))

        await self.db.execute("""
            UPDATE projects.project
            SET name = $1,
               thread_id = $2,
               coordinates = $3,
               description = $4,
               completed_on = $5,
               owner_id = $6,
               pin_id = $7,
               dimension = $8
            WHERE project_id = $9
            AND guild_id = $10
        """, updated.name, updated.thread_id, updated.coordinates, updated.description,
            updated.completed_on, updated.owner_id, updated.pin_id,
            updated.dimension, updated.project_id, guild_id)

        return updated

    async def fetch_status(self, project_id: int) -> StatusDB:
        data = await self.db.fetchrow("""
            SELECT status, since FROM projects.status
            WHERE project_id = $1
            ORDER BY since DESC
            LIMIT 1
        """, project_id)

        if not data:
            raise NotFound("Project Status")

        return StatusDB.model_validate(dict(data))

    async def create_status(self, project_id: int, model: StatusIn) -> StatusDB:
        data = await self.db.fetchrow("""
            INSERT INTO projects.status(project_id, status)
            VALUES ($1, $2)
            RETURNING status, since
        """, project_id, model.status)

        return StatusDB.model_validate(dict(data))
