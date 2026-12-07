"""Copy the saved answers in the local SQLite database into Postgres (Supabase), so the
searches already paid for are still saved after deploying. Run from the repo root,
with DATABASE_URL set in .env:

    .venv/bin/python -m storage.copy_cache

Answers already in Postgres are kept; the local database isn't changed.
"""

import sqlite3
import sys

from dotenv import load_dotenv

import storage

BATCH = 500


def main() -> int:
    load_dotenv(storage.REPO_ROOT / ".env")
    if not storage.database_url():
        print("Set DATABASE_URL in .env to the Supabase connection string first.")
        return 1
    path = storage.db_path()
    if not path.exists():
        print(f"No local database at {path}.")
        return 1

    rows = sqlite3.connect(path).execute("SELECT kind, key, fetched_at, value FROM cache").fetchall()
    for start in range(0, len(rows), BATCH):
        with storage._postgres_pool().connection() as connection:
            connection.cursor().executemany(
                "INSERT INTO checki.cache VALUES (%s, %s, %s, %s) ON CONFLICT (kind, key) DO NOTHING",
                rows[start:start + BATCH],
            )
        print(f"Copied {min(start + BATCH, len(rows))} of {len(rows)} saved answers")
    storage._postgres_pool().close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
