import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, Depends
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from scalar_fastapi import get_scalar_api_reference, Theme, AgentScalarConfig
from fastapi.middleware.cors import CORSMiddleware

from src.dependencies.database import db
from src.dependencies.r2_client import init_r2_client

from src.routes import api_router
from src.routes.auth import auth_router
from src.settings import settings
from src.tasks.quests import quest_maintenance_loop
from src.tasks.rollback import rollback_workers
from telemetry import setup_telemetry


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_r2_client()
    setup_telemetry()
    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthcheck,docs,openapi.json,")
    await db.init_pool()

    quest_task = asyncio.create_task(quest_maintenance_loop()) if settings.QUEST_TASKS_ENABLED else None
    rollback_task = asyncio.create_task(rollback_workers()) if settings.ROLLBACK_ENABLED else None

    yield

    for task in (quest_task, rollback_task):
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    await db.close_pool()

app = FastAPI(
    title="Nexuscore",
    description="The backend for all Everthorn internal services",
    version="1.0.0",
    docs_url='/docs/swagger',
    redoc_url=None,
    root_path="/api",
    lifespan=lifespan,
    redirect_slashes=False,
)

@app.get("/docs", include_in_schema=False)
async def scalar_html():
    return get_scalar_api_reference(
        # Your OpenAPI document
        openapi_url=app.openapi_url,
        scalar_proxy_url="https://proxy.scalar.com",
        theme=Theme.ALTERNATE,
        agent=AgentScalarConfig(disabled=True),
        servers=[{"url": "http://localhost:8000/api"}, {"url": "https://api.everthorn.net"}],
        persist_auth=True,
        authentication={
            'preferredSecurityScheme': 'OAuth2ClientCredentials',
        }
    )

origins = [
    "http://localhost:3000",
    "https://localhost:3000",
    "https://api.everthorn.net",
    "https://everthorn.net",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(api_router, prefix='/v1')

@app.get("/healthcheck", include_in_schema=False)
async def health_check():
    """
    Used by GCP to check for instance health,
    GCP will automatically restart the instance if this health check
    returns a 404 3 times in a row
    """
    return Response(status_code=200)
