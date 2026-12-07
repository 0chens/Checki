"""The Checki API as a Vercel Function. vercel.json sends every /api/... request here;
FastAPI sees the original path, so the routes in backend/app/api/routes.py answer as they
do locally. Saved answers go to Postgres (DATABASE_URL), since Vercel keeps no files.
"""

import os
import sys
from pathlib import Path

# Vercel stops a function once it has answered: no background refreshes, and store
# checks run on Browser Use's servers instead of here (store_checks.runs_hosted).
os.environ.setdefault("CHECKI_SERVERLESS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the repo root's packages

from backend.app.main import app  # noqa: E402,F401
