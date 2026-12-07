"""Checki's database: ``data/cache/checki.db`` (SQLite, gitignored) on your computer,
or Postgres (Supabase) when ``DATABASE_URL`` is set, as on Vercel, where files don't last.

Everything Checki gets from a paid or rate-limited service is saved here with the
time it was fetched. A repeat request inside that answer's time to live (TTL)
reuses it instead of calling the service again; an outdated or missing answer is
fetched and saved. Each caller picks its TTL when reading, so one table holds:

* Google Shopping, Google Maps and location searches (SerpApi),
* Google Places store rosters and branch lookups,
* Claude's search phrasings,
* store website checks: one branch's price and stock for one list item.

``api_calls`` logs every request a service answered, live or from the database,
so ``/api/usage`` can show how many calls the cache saved.

Older JSON files under ``data/cache/serpapi`` are imported once, the first time
the SQLite database is opened, so searches already paid for stay cached.
``python -m storage.copy_cache`` copies the SQLite answers into Postgres.

In Postgres the tables live in their own ``checki`` schema, which Supabase's Data
API doesn't serve, so the website's public key can't read or change them.
"""

from __future__ import annotations

import atexit
import hashlib
import logging
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Callable, TypeVar

REPO_ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = REPO_ROOT / "data" / "cache"
DEFAULT_DB_PATH = CACHE_DIR / "checki.db"

# Rows older than this are deleted when the database is opened (longest TTL is a year).
_KEEP_SECONDS = 400 * 24 * 60 * 60
_KEEP_CALL_LOG_SECONDS = 90 * 24 * 60 * 60

_SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    fetched_at REAL NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (kind, key)
);
CREATE TABLE IF NOT EXISTS api_calls (
    at REAL NOT NULL,
    service TEXT NOT NULL,
    kind TEXT NOT NULL,
    cached INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS api_calls_at ON api_calls (at);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# Postgres: double precision for times (Postgres REAL would round them to minutes), and
# row level security on with no policies, so only the database owner reaches them.
_POSTGRES_SCHEMA = [
    "CREATE SCHEMA IF NOT EXISTS checki",
    """CREATE TABLE IF NOT EXISTS checki.cache (
        kind text NOT NULL,
        key text NOT NULL,
        fetched_at double precision NOT NULL,
        value text NOT NULL,
        PRIMARY KEY (kind, key)
    )""",
    """CREATE TABLE IF NOT EXISTS checki.api_calls (
        at double precision NOT NULL,
        service text NOT NULL,
        kind text NOT NULL,
        cached integer NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS api_calls_at ON checki.api_calls (at)",
    "ALTER TABLE checki.cache ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE checki.api_calls ENABLE ROW LEVEL SECURITY",
]

T = TypeVar("T")
logger = logging.getLogger(__name__)

_local = threading.local()
_setup_lock = threading.Lock()
_set_up: set[str] = set()
# Two requests for the same uncached answer wait for one fetch instead of paying twice.
_fetch_locks = [threading.Lock() for _ in range(64)]


def db_path() -> Path:
    return Path(os.getenv("CHECKI_DB_PATH", DEFAULT_DB_PATH))


def database_url() -> str:
    """Postgres connection string (Supabase's connection pooler), or "" for SQLite."""
    return os.getenv("DATABASE_URL", "").strip()


def background_work_allowed() -> bool:
    """False on serverless hosts (Vercel), which stop a function once it has answered,
    so work started for later (a background refresh) would be cut off."""
    return not os.getenv("CHECKI_SERVERLESS", "").strip()


def digest(text: str) -> str:
    """A short, stable key for any text."""
    return hashlib.sha1(text.encode()).hexdigest()[:20]


def _sqlite() -> sqlite3.Connection:
    """This thread's SQLite connection (they can't be shared across threads)."""
    path = str(db_path())
    connection = getattr(_local, "connection", None)
    if connection is not None and getattr(_local, "path", None) == path:
        return connection
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30, isolation_level=None)  # autocommit
    connection.execute("PRAGMA journal_mode=WAL")  # readers don't wait for writers
    connection.execute("PRAGMA synchronous=NORMAL")
    with _setup_lock:
        if path not in _set_up:
            connection.executescript(_SQLITE_SCHEMA)
            _delete_old(lambda sql, params: connection.execute(sql, params), "")
            _import_json_cache(connection)
            _set_up.add(path)
    _local.connection, _local.path = connection, path
    return connection


_pool = None


def _postgres_pool():
    """A few connections shared by every thread, opened on first use. ``prepare_threshold=None``
    because Supabase's transaction pooler can't keep prepared statements."""
    global _pool
    with _setup_lock:
        if _pool is None:
            from psycopg_pool import ConnectionPool

            pool = ConnectionPool(
                database_url(),
                min_size=1,
                max_size=int(os.getenv("DATABASE_POOL_SIZE", "8")),
                kwargs={"autocommit": True, "prepare_threshold": None, "connect_timeout": 10},
                open=True,
            )
            with pool.connection() as connection:
                for statement in _POSTGRES_SCHEMA:
                    connection.execute(statement)
                _delete_old(lambda sql, params: connection.execute(sql, params), "checki.")
            _pool = pool
            atexit.register(pool.close)  # its worker threads must stop before Python exits
    return _pool


def _delete_old(execute, schema: str) -> None:
    now = time.time()
    placeholder = "%s" if schema else "?"
    execute(f"DELETE FROM {schema}cache WHERE fetched_at < {placeholder}", (now - _KEEP_SECONDS,))
    execute(f"DELETE FROM {schema}api_calls WHERE at < {placeholder}", (now - _KEEP_CALL_LOG_SECONDS,))


def _database_errors() -> tuple[type[Exception], ...]:
    if not database_url():
        return (sqlite3.Error,)
    import psycopg

    return (psycopg.Error,)


def _run(sql: str, params=(), fetch: str | None = None):
    """Run one statement on whichever database is set up. ``{t}`` in ``sql`` is where
    the tables are ("" in SQLite, "checki." in Postgres); ``?`` marks the parameters.
    ``fetch`` is "one", "all" or None."""
    if not database_url():
        cursor = _sqlite().execute(sql.format(t=""), params)
        return cursor.fetchone() if fetch == "one" else cursor.fetchall() if fetch == "all" else None
    import psycopg

    statement = sql.format(t="checki.").replace("?", "%s")
    for attempt in range(2):
        try:
            with _postgres_pool().connection() as connection:
                cursor = connection.execute(statement, params)
                return cursor.fetchone() if fetch == "one" else cursor.fetchall() if fetch == "all" else None
        except psycopg.OperationalError:
            if attempt:  # a dropped connection is replaced once; a second failure is real
                raise


def _import_json_cache(connection: sqlite3.Connection) -> None:
    """Copy the SerpApi answers cached as JSON files before the database existed.

    Their file names keep the same key the SerpApi client uses, so they are hits.
    """
    if connection.execute("SELECT 1 FROM meta WHERE key = 'json_cache_imported'").fetchone():
        return
    rows = []
    for path in sorted((CACHE_DIR / "serpapi").glob("*-*.json")):
        kind, _, key = path.stem.partition("-")
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            rows.append((f"serpapi_{kind}", key, float(saved["fetched_at"]), json.dumps(saved["data"])))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    connection.execute("BEGIN")
    connection.executemany("INSERT OR IGNORE INTO cache VALUES (?, ?, ?, ?)", rows)
    connection.execute("INSERT INTO meta VALUES ('json_cache_imported', ?)", (str(len(rows)),))
    connection.execute("COMMIT")


# --------------------------------------------------------------------------
# Cached answers
# --------------------------------------------------------------------------

def _saved(kind: str, key: str):
    """(value, fetched_at) of the saved answer, however old, or None."""
    row = _run("SELECT value, fetched_at FROM {t}cache WHERE kind = ? AND key = ?", (kind, key), "one")
    return None if row is None else (json.loads(row[0]), row[1])


def get(kind: str, key: str, ttl_seconds: float):
    """(value, fetched_at) if saved less than ``ttl_seconds`` ago, else None."""
    saved = _saved(kind, key)
    if saved is None or time.time() - saved[1] > ttl_seconds:
        return None
    return saved


def get_prefix(kind: str, key_prefix: str, ttl_seconds: float) -> dict[str, tuple[object, float]]:
    """Every answer of ``kind`` whose key starts with ``key_prefix`` and is inside its TTL."""
    rows = _run(
        "SELECT key, value, fetched_at FROM {t}cache WHERE kind = ? AND substr(key, 1, ?) = ? AND fetched_at >= ?",
        (kind, len(key_prefix), key_prefix, time.time() - ttl_seconds),
        "all",
    )
    return {key: (json.loads(value), fetched_at) for key, value, fetched_at in rows}


def put(kind: str, key: str, value, fetched_at: float | None = None) -> float:
    """Save an answer (replacing any older one). Returns its fetched_at."""
    fetched_at = time.time() if fetched_at is None else fetched_at
    try:
        _run(
            """INSERT INTO {t}cache VALUES (?, ?, ?, ?) ON CONFLICT (kind, key)
               DO UPDATE SET fetched_at = excluded.fetched_at, value = excluded.value""",
            (kind, key, fetched_at, json.dumps(value)),
        )
    except _database_errors() as error:
        # A cache miss next time is fine; never fail the request over it.
        logger.warning("Couldn't save a %s answer: %s", kind, error)
    return fetched_at


_refreshing: set[tuple[str, str]] = set()
_refreshing_lock = threading.Lock()


def _refresh_in_background(kind: str, key: str, fetch: Callable[[], T], service: str) -> None:
    """Fetch a fresh answer on another thread and save it (once per key at a time)."""
    with _refreshing_lock:
        if (kind, key) in _refreshing:
            return
        _refreshing.add((kind, key))

    def refresh():
        try:
            put(kind, key, fetch())
            log_call(service, kind, cached=False)
        except Exception as error:  # noqa: BLE001 - the stale answer was already served
            logger.warning("Background refresh of %s failed: %s", kind, error)
        finally:
            with _refreshing_lock:
                _refreshing.discard((kind, key))

    threading.Thread(target=refresh, name=f"refresh-{kind}", daemon=True).start()


def cached(
    kind: str,
    key: str,
    ttl_seconds: float,
    fetch: Callable[[], T],
    *,
    service: str,
    stale_seconds: float = 0,
) -> tuple[T, float]:
    """The saved answer if it is inside its TTL, otherwise ``fetch()``'s, saved for next time.

    With ``stale_seconds`` (longer than the TTL), an answer past its TTL but younger than
    that is still returned at once, and a fresh one is fetched in the background for
    the next request: the same calls as before, without waiting for them.

    Returns (value, fetched_at). Errors from ``fetch`` propagate and nothing is saved.
    """
    saved = _saved(kind, key)  # one read for both the fresh and the stale test
    age = None if saved is None else time.time() - saved[1]
    hit = saved if age is not None and age <= ttl_seconds else None
    if (
        hit is None and age is not None and age <= stale_seconds
        and stale_seconds > ttl_seconds and background_work_allowed()
    ):
        _refresh_in_background(kind, key, fetch, service)
        log_call(service, kind, cached=True)
        return saved
    if hit is None:
        with _fetch_locks[hash((kind, key)) % len(_fetch_locks)]:
            hit = get(kind, key, ttl_seconds)  # fetched by another request while we waited?
            if hit is None:
                value = fetch()
                fetched_at = put(kind, key, value)
                log_call(service, kind, cached=False)
                return value, fetched_at
    log_call(service, kind, cached=True)
    return hit


# --------------------------------------------------------------------------
# Call log
# --------------------------------------------------------------------------

def log_call(service: str, kind: str, cached: bool) -> None:
    try:
        _run("INSERT INTO {t}api_calls VALUES (?, ?, ?, ?)", (time.time(), service, kind, int(cached)))
    except _database_errors() as error:
        logger.warning("Couldn't log a %s call: %s", kind, error)


def usage(days: int = 30) -> list[dict]:
    """Requests per service and kind over the last ``days``: live calls and cache hits."""
    rows = _run(
        """SELECT service, kind, SUM(1 - cached), SUM(cached) FROM {t}api_calls
           WHERE at >= ? GROUP BY service, kind ORDER BY service, kind""",
        (time.time() - days * 24 * 60 * 60,),
        "all",
    )
    return [{"service": s, "kind": k, "liveCalls": live, "fromCache": hits} for s, k, live, hits in rows]
