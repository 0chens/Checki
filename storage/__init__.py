"""Checki's local database: ``data/cache/checki.db`` (SQLite, gitignored).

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
the database is opened, so searches already paid for stay cached.
"""

from __future__ import annotations

import hashlib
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

_SCHEMA = """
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

T = TypeVar("T")

_local = threading.local()
_setup_lock = threading.Lock()
_set_up: set[str] = set()
# Two requests for the same uncached answer wait for one fetch instead of paying twice.
_fetch_locks = [threading.Lock() for _ in range(64)]


def db_path() -> Path:
    return Path(os.getenv("CHECKI_DB_PATH", DEFAULT_DB_PATH))


def digest(text: str) -> str:
    """A short, stable key for any text."""
    return hashlib.sha1(text.encode()).hexdigest()[:20]


def _connection() -> sqlite3.Connection:
    """This thread's connection (SQLite connections can't be shared across threads)."""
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
            connection.executescript(_SCHEMA)
            now = time.time()
            connection.execute("DELETE FROM cache WHERE fetched_at < ?", (now - _KEEP_SECONDS,))
            connection.execute("DELETE FROM api_calls WHERE at < ?", (now - _KEEP_CALL_LOG_SECONDS,))
            _import_json_cache(connection)
            _set_up.add(path)
    _local.connection, _local.path = connection, path
    return connection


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

def get(kind: str, key: str, ttl_seconds: float):
    """(value, fetched_at) if saved less than ``ttl_seconds`` ago, else None."""
    row = _connection().execute(
        "SELECT value, fetched_at FROM cache WHERE kind = ? AND key = ?", (kind, key)
    ).fetchone()
    if row is None or time.time() - row[1] > ttl_seconds:
        return None
    return json.loads(row[0]), row[1]


def get_prefix(kind: str, key_prefix: str, ttl_seconds: float) -> dict[str, tuple[object, float]]:
    """Every answer of ``kind`` whose key starts with ``key_prefix`` and is inside its TTL."""
    rows = _connection().execute(
        "SELECT key, value, fetched_at FROM cache WHERE kind = ? AND key >= ? AND key < ? AND fetched_at >= ?",
        (kind, key_prefix, key_prefix + "￿", time.time() - ttl_seconds),
    ).fetchall()
    return {key: (json.loads(value), fetched_at) for key, value, fetched_at in rows}


def put(kind: str, key: str, value, fetched_at: float | None = None) -> float:
    """Save an answer (replacing any older one). Returns its fetched_at."""
    fetched_at = time.time() if fetched_at is None else fetched_at
    try:
        _connection().execute(
            "INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?)", (kind, key, fetched_at, json.dumps(value))
        )
    except sqlite3.Error:
        pass  # A cache miss next time is fine; never fail the request over it.
    return fetched_at


def cached(kind: str, key: str, ttl_seconds: float, fetch: Callable[[], T], *, service: str) -> tuple[T, float]:
    """The saved answer if it is inside its TTL, otherwise ``fetch()``'s, saved for next time.

    Returns (value, fetched_at). Errors from ``fetch`` propagate and nothing is saved.
    """
    hit = get(kind, key, ttl_seconds)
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
        _connection().execute(
            "INSERT INTO api_calls VALUES (?, ?, ?, ?)", (time.time(), service, kind, int(cached))
        )
    except sqlite3.Error:
        pass


def usage(days: int = 30) -> list[dict]:
    """Requests per service and kind over the last ``days``: live calls and cache hits."""
    rows = _connection().execute(
        """SELECT service, kind, SUM(cached = 0), SUM(cached = 1) FROM api_calls
           WHERE at >= ? GROUP BY service, kind ORDER BY service, kind""",
        (time.time() - days * 24 * 60 * 60,),
    ).fetchall()
    return [{"service": s, "kind": k, "liveCalls": live, "fromCache": hits} for s, k, live, hits in rows]
