import os

# Settings are read on import; tests never connect to anything
for name in ("JWT_SECRET", "DATABASE_NAME", "DATABASE_USER", "DATABASE_PASSWORD", "DATABASE_HOST",
             "WEBHOOK_URL", "R2_ACCESS_KEY", "R2_SECRET_KEY", "R2_ACCOUNT_ID", "R2_BUCKET_NAME"):
    os.environ.setdefault(name, "test")
