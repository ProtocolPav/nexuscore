from datetime import date

from pydantic import Field
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    TOKEN_TTL_SECONDS: int = 3600
    DATABASE_NAME: str
    DATABASE_USER: str
    DATABASE_PASSWORD: str
    DATABASE_HOST: str
    DATABASE_PORT: int = 5432
    WEBHOOK_URL: str
    R2_ACCESS_KEY: str
    R2_SECRET_KEY: str
    R2_ACCOUNT_ID: str
    R2_BUCKET_NAME: str
    OTEL_EXPORTER_OTLP_ENDPOINT: str = "http://tempo:4317"
    POSTHOG_API_KEY: str = ""
    QUEST_TASKS_ENABLED: bool = True
    QUEST_TASKS_INTERVAL_SECONDS: int = 60
    DAILY_QUEST_BACKLOG_DAYS: int = 7
    # Over 24 hours, consecutive daily quests overlap
    DAILY_QUEST_DURATION_HOURS: int = Field(default=30, ge=24, le=48)
    ROLLBACK_ENABLED: bool = True
    # Last day (inclusive, UTC) of data that goes into a year's Rollback
    ROLLBACK_DATA_UNTIL: date = date(2026, 12, 26)
    ROLLBACK_WORKERS: int = Field(default=2, ge=1)

settings = Settings()