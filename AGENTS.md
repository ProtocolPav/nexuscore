# AGENTS.md - Nexuscore Development Guide

## Project Overview

- **Project**: Nexuscore - FastAPI backend for Everthorn internal services
- **Language**: Python 3.12
- **Framework**: FastAPI with asyncpg (async PostgreSQL)
- **Database**: PostgreSQL

## Architecture

The application follows a Router -> Service -> Repository architecture:
- **Router (src/routes)**: Handles HTTP requests, validates input via Pydantic models, and delegates to services.
- **Service (src/services)**: Orchestrates multiple repositories, aggregates data, performs business logic and validation.
- **Repository (src/repositories)**: Handles all database interactions using raw SQL with asyncpg, returns DB models.
- **Models (src/models)**: 
  - DB models (suffix `DB`) represent actual database tables with all fields.
  - Out models (suffix `Out`) exclude some fields and include others for API responses.
  - Input models (suffix `In`) are used for request validation.
  - Update models (suffix `Update`) must have all fields as optional

## Running the Application

### Development
```bash
pip install -r requirements.txt
PYTHONPATH=. python -m fastapi run src/main.py --host 0.0.0.0 --port 8000
```

### Development database
```bash
uv run reset-db            # nexuscore_dev, created again with all migrations and test data
uv run reset-db events     # nexuscore_dev_events, for working on a feature next to another one
uv run reset-db events --delete
```
It needs `tests.env`, see Testing. Only use databases with these names, because others can hold data that must be kept. The test data is in `tools/dev_tools/fixtures/`, and the keys and ids are in `README.md`.

### Migrations
```bash
uv run alembic revision --head heads -m "<short-description>"
uv run alembic upgrade heads
```
Always use `heads`, because branches that were merged separately can each end in their own migration. Never change `down_revision` in a migration that has already run somewhere: Alembic then skips the new parent without an error.

Follow `.agents/skills/database-change/SKILL.md` for every change to the database. It includes updating the test data.

### Docker
```bash
docker build -t nexuscore .
docker run -e JWT_SECRET=xxx -e DATABASE_NAME=xxx -e DATABASE_USER=xxx -e DATABASE_PASSWORD=xxx -e DATABASE_HOST=xxx -e WEBHOOK_URL=xxx nexuscore
```

## Environment Variables

Required environment variables:
- `JWT_SECRET` - Secret key for JWT signing
- `DATABASE_NAME` - PostgreSQL database name
- `DATABASE_USER` - Database user
- `DATABASE_PASSWORD` - Database password
- `DATABASE_HOST` - Database host
- `DATABASE_PORT` - Database port (default: 5432)
- `WEBHOOK_URL` - Discord webhook URL

Optional:
- `QUEST_TASKS_ENABLED` - Run the quest background loop: abandons progress on expired quests and generates daily quests (default: true)
- `QUEST_TASKS_INTERVAL_SECONDS` - How often the quest background loop runs (default: 60)
- `DAILY_QUEST_DURATION_HOURS` - How long each daily quest runs from its UTC midnight start, 24-48. Over 24, consecutive dailies overlap so players can finish the previous day's quest (default: 30)
- `DAILY_QUEST_BACKLOG_DAYS` - How many days of daily quests to keep generated, including today, so admins can customise upcoming ones (default: 7)
- `ROLLBACK_ENABLED` - Serve the yearly Rollback (year in review) routes and run its compute workers (default: true)
- `ROLLBACK_DATA_UNTIL` - Last UTC day (inclusive) of data that goes into the Rollback, `YYYY-MM-DD` (default: 2026-12-26)
- `ROLLBACK_WORKERS` - How many Rollbacks are computed at the same time (default: 2)

## Code Style Guidelines

### Imports
Order imports in the following groups:
1. Standard library (`secrets`, `typing`)
2. Third-party packages (`fastapi`, `asyncpg`, `pydantic`)
3. Local application imports (`src.dependencies`, `src.models`, `src.routes`, `src.services`, `src.repositories`)

Example:
```python
import secrets
from typing import Optional

from argon2 import PasswordHasher
from fastapi import APIRouter, Depends, Form

from src.dependencies.auth import get_current_client
from src.dependencies.database import db
from src.dependencies.services import get_quest_service
from src.dependencies.repositories import get_quest_repository

from src.models.auth import ClientCreateRequest
from src.models.quests.quest import QuestDB, QuestOut
from src.services.quest import QuestService
from src.repositories.quest import QuestRepository
```

### Naming Conventions
- **Classes**: PascalCase (e.g., `Database`, `BaseModel`, `TokenResponse`)
- **Functions/Variables**: snake_case (e.g., `get_token`, `db_pool`, `client_id`)
- **Constants**: UPPER_SNAKE_CASE (e.g., `JWT_ALGORITHM`, `TOKEN_TTL_SECONDS`)
- **Files**: snake_case (e.g., `auth.py`, `database.py`, `base.py`)

### Type Hints
- Use Python's `typing` module for complex types
- Use built-in types directly where possible (e.g., `list[str]` over `List[str]`)
- Use `Optional[T]` instead of `Union[T, None]`
- Always include return types on functions

### Pydantic Models (v2)
- Use `pydantic.BaseModel` as base class
- Use `.model_json_schema()` not `.schema()` for schema generation
- Use `model_validate()` not `.parse_obj()` for validation
- Use `model_dump()` not `.dict()` for serialization

### Async/Await
- All database operations use `asyncpg` and must be async
- Use `async with` for context managers (transactions, pool acquisition)
- Use `await` for all async calls

### Error Handling
- Use exceptions from `src.errors` only (e.g., `NotFound`, `BadRequest`, `AlreadyExists`)
- Never use `HTTPException` or `SecurityException` directly
- Add new exception classes to `src/errors.py` if needed

### SQL Queries
- Use parameterized queries with `$1`, `$2`, etc.
- Use raw SQL strings (not ORM)
- Keep queries in repository methods

### Configuration
- Use `pydantic_settings.BaseSettings` for configuration
- Use uppercase field names for environment variables
- Access via `settings` singleton from `src.config`

### API Routes
- Use `APIRouter` for route organization
- Use prefixes to group routes (e.g., `/auth`, `/v1`)
- Use tags for OpenAPI documentation
- Use `Security` for dependency injection with scopes
- Depend on services via `Depends(get_*_service)`

### Database
- Access pool via `db.pool` (from `src.dependencies.database`)
- Use transactions for multi-statement operations
- Use connection context managers for safe cleanup

## Project Structure

```
src/
├── main.py              # FastAPI app entry point
├── config.py            # Settings configuration
├── dependencies/        # Dependency injection (auth, database, services, repositories)
├── models/              # Pydantic models (DB, Out, In)
├── repositories/        # Database interaction layer (returns DB models)
├── services/            # Business logic layer (returns Out models)
├── routes/              # API route handlers (Router layer)
├── tasks/               # Background loops started from the app lifespan (quests, rollback workers)
├── utils/               # Utility classes and functions
└── errors.py            # Custom exception classes

tools/dev_tools/         # Development commands
└── fixtures/            # Test data for the development database
```

## Common Patterns

### Creating a Model
```python
from pydantic import BaseModel
from typing import Optional

class QuestDB(BaseModel):
    quest_id: int
    name: str
    description: Optional[str] = None
```

### Creating a Repository
```python
from src.dependencies.database import Database
from src.models.quests.quest import QuestDB, QuestIn

class QuestRepository:
    def __init__(self, db: Database):
        self.db = db

    async def fetch(self, quest_id: int) -> QuestDB:
        data = await self.db.pool.fetchrow(
            "SELECT * FROM quests_v3.quests WHERE quest_id = $1", quest_id
        )
        return QuestDB.model_validate(dict(data))
```

### Creating a Service
```python
from src.repositories.quests.quest import QuestRepository
from src.models.quests.quest import QuestIn, QuestOut

class QuestService:
    def __init__(self, quest_repo: QuestRepository):
        self.quest_repo = quest_repo

    async def create(self, model: QuestIn) -> QuestOut:
        quest_db = await self.quest_repo.create(model)
        return QuestOut(**quest_db.model_dump())
```

### Creating a Route
```python
from fastapi import APIRouter, status, Security, Depends
from src.dependencies.auth import Scope, get_guild_client
from src.dependencies.services import get_quest_service
from src.models.auth import TokenPayload
from src.models.quests.quest import QuestIn, QuestOut

router = APIRouter(prefix="/quests", tags=["Quests"])

@router.post("", status_code=status.HTTP_201_CREATED)
async def create_quest(
    body: QuestIn,
    _: TokenPayload = Security(get_guild_client, scopes=[Scope.GUILDS_WRITE]),
    service: QuestService = Depends(get_quest_service)
) -> QuestOut:
    return await service.create(body)
```

## Testing

- Every change in behaviour comes with tests, in the same pull request.
- Every bug gets a test that fails first, and then the fix.
- When nobody has said what should happen, ask Pavel. Don't guess, and don't copy what the code does now.
- The tests are the rules for how the API works. Ask Pavel before you change what an existing test expects.

Follow `.agents/skills/write-tests/SKILL.md` for every test you write. It has the list of cases to go through.

Tests live in `tests/`. Run them from the project folder with:
```bash
uv run test
```
Anything after it goes to pytest, e.g. `uv run test tests/routes/quests -k edit`.

```
tests/
├── helpers/      # What tests share: sending requests, making quests and activity, known bugs
├── unit/         # Doesn't need a database
├── routes/       # Requests to the API, with a real Postgres. One file per topic
└── dev_tools/    # The development commands and their test data
```

Tests in `routes/` and most in `dev_tools/` need Postgres, and are skipped until you set it up. Copy `tests.env.example` to `tests.env` and fill in the password. Environment variables win over the file. Every run creates and migrates a new database and deletes it afterwards, so never keep anything in it. A second run at the same time waits for the first. The tests refuse any database whose name doesn't end in `_test`, or that isn't on this computer.

Tests of routes use the `guild` fixture, which is a new guild with its own token and one user, so tests don't see each other's data. Send requests with `guild.get(...)`, `guild.post(...)` and so on, and check the answer with `ok(response)` or `refused(response, 404, "quest")` from `tests/helpers/api.py`. The other files in `tests/helpers/` make quests, daily templates, projects and activity.

A test that finds a bug you aren't fixing now gets its own issue and a mark from `tests/helpers/known_bugs.py`. The run stays green, and fails once the bug is fixed until the mark is removed.

GitHub Actions runs all tests, including the database ones, on every pull request (`.github/workflows/tests.yml`). It fails when they run less than 90% of the code. `uv run test --cov --cov-report=term-missing:skip-covered` shows which lines are missing.

The `test` and `reset-db` commands come from the `tools/` package, which is only installed in development.

## Linting

There is currently no linting configured for this project. Consider adding `ruff` or `flake8` in the future.