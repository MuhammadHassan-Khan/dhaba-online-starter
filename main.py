"""Vercel entry point: the same app that `uv run fastapi dev` runs locally.

Vercel imports THIS file and looks for an ASGI app called `app`.
"""

from app.database import init_db
from app.main import app  # noqa: F401  (this is the ASGI app Vercel serves)
from app.security import ensure_staff_account

# Serverless platforms do not always run lifespan events, so prepare the database
# here as well. Both calls are idempotent: running them a second time changes nothing.
init_db()
ensure_staff_account(None)
