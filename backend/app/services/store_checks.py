"""Check a compared store's own website for that branch's price and stock.

The compare page asks for one store at a time, because a check runs a Browser
Use agent in a cloud browser for a few minutes and costs Browser Use credits.
A check:

1. finds the store's branch near the user with Google Places, for its website
   and address (the same lookup the store map uses);
2. has Claude write similar phrasings for each list item (query_variants);
3. runs one Browser Use agent on the store's website, which sets the site to
   that branch and searches each item with the list's own words first
   (store_search).

The agent's raw results are saved under data/cache/store_checks for 6 hours,
like Google Shopping prices. The comparison (comparison.py) reads them and, for
that store, uses the website's price and stock, picked with the same matching
rules it applies to Google Shopping listings.

Checks run in background threads. Their status lives in memory, so a server
restart forgets running checks; saved results stay on disk.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import httpx

from backend.app.services.store_map import locate_branch

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CACHE_DIR = REPO_ROOT / "data" / "cache" / "store_checks"
CHECK_TTL_SECONDS = 6 * 60 * 60  # same as Google Shopping prices
PHRASINGS_PER_ITEM = 3
RESULTS_PER_SEARCH = 5
FINISHED_JOB_TTL_SECONDS = 60 * 60

# "100 Cambridge St, Boston, MA 02114, USA" -> "02114"
_ZIP_IN_ADDRESS = re.compile(r",\s*[A-Z]{2}\s+(\d{5})(?:-\d{4})?\b")


class StoreCheckError(RuntimeError):
    """A check that couldn't run or didn't finish. The message is shown to the user."""


def is_configured() -> bool:
    """Checks need Browser Use (the agent and its browser) and Google Places (the branch and its website).
    Claude's similar phrasings are optional: without ANTHROPIC_API_KEY the list's own words are used."""
    return all(os.getenv(name, "").strip() for name in ("BROWSER_USE_API_KEY", "GOOGLE_PLACES_API_KEY"))


def search_text(item) -> str:
    """What the store's site is searched for: the picked product, or the search words for "any brand" items."""
    return " ".join((item.query if item.anyBrand else item.title).split())


def item_key(item) -> str:
    return f"{'any' if item.anyBrand else 'product'}:{search_text(item).lower()}"


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9%.]+", " ", text.lower()).split())


# --------------------------------------------------------------------------
# Saved results
# --------------------------------------------------------------------------

def _cache_dir() -> Path:
    return Path(os.getenv("STORE_CHECKS_CACHE_DIR", DEFAULT_CACHE_DIR))


def _store_key(store_name: str, lat: float, lng: float) -> str:
    # Rounded like the Google Maps lookups, so nearby users share a check of the same branch.
    raw = f"{' '.join(store_name.lower().split())}|{lat:.2f},{lng:.2f}"
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def _cache_path(store_name: str, lat: float, lng: float) -> Path:
    return _cache_dir() / f"check-{_store_key(store_name, lat, lng)}.json"


def load_check(store_name: str, lat: float, lng: float) -> dict | None:
    """This store's saved website check near (lat, lng), with only the items checked in the
    last 6 hours, or None. Items: {item_key: {checkedAt, phrasings, queryUsed, results}}."""
    try:
        check = json.loads(_cache_path(store_name, lat, lng).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    now = time.time()
    items = {
        key: entry for key, entry in check.get("items", {}).items()
        if now - entry.get("checkedAt", 0) <= CHECK_TTL_SECONDS
    }
    return {**check, "items": items} if items else None


def _save_check(store_name: str, lat: float, lng: float, details: dict, items: dict) -> None:
    """Add newly checked items to the store's saved check."""
    saved = load_check(store_name, lat, lng) or {"items": {}}
    saved.update(details)
    saved["items"] = {**saved["items"], **items}
    path = _cache_path(store_name, lat, lng)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved), encoding="utf-8")
    except OSError as error:
        raise StoreCheckError(f"Couldn't save the store check: {error}") from None


# --------------------------------------------------------------------------
# Background checks
# --------------------------------------------------------------------------

@dataclass
class StoreCheckJob:
    id: str
    storeName: str
    status: str  # running | done | failed
    startedAt: float
    key: str
    site: str | None = None
    error: str | None = None
    finishedAt: float | None = None


_jobs: dict[str, StoreCheckJob] = {}
_jobs_lock = threading.Lock()
# A few stores at a time; Browser Use's free tier allows 10 browsers at once.
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="store-check")


def start_check(store_name: str, address: str | None, lat: float, lng: float, items) -> StoreCheckJob:
    """Start checking this store's website for these list items, or return the same
    check if it is already running."""
    key = check_key(store_name, lat, lng, items)
    now = time.time()
    with _jobs_lock:
        for job_id, job in list(_jobs.items()):
            if job.finishedAt and now - job.finishedAt > FINISHED_JOB_TTL_SECONDS:
                del _jobs[job_id]
            elif job.key == key and job.status == "running":
                return job
        job = StoreCheckJob(id=uuid.uuid4().hex, storeName=store_name, status="running", startedAt=now, key=key)
        _jobs[job.id] = job
    _pool.submit(_run_check, job, address, lat, lng, list(items))
    return job


def get_job(job_id: str) -> StoreCheckJob | None:
    return _jobs.get(job_id)


def check_key(store_name: str, lat: float, lng: float, items) -> str:
    """One check of one store branch for one set of list items."""
    return _store_key(store_name, lat, lng) + "|" + ",".join(sorted({item_key(item) for item in items}))


def running_job(store_name: str, lat: float, lng: float) -> StoreCheckJob | None:
    """The newest check of this store branch that is still running, whoever started it."""
    prefix = _store_key(store_name, lat, lng) + "|"
    with _jobs_lock:
        running = [job for job in _jobs.values() if job.status == "running" and job.key.startswith(prefix)]
    return max(running, key=lambda job: job.startedAt, default=None)


def is_fresh(store_name: str, lat: float, lng: float, items, max_age_seconds: float) -> bool:
    """True if the store's website was checked for every one of these items within max_age_seconds."""
    check = load_check(store_name, lat, lng)
    if not check:
        return False
    now = time.time()
    for item in items:
        entry = check["items"].get(item_key(item))
        if entry is None or now - entry.get("checkedAt", 0) > max_age_seconds:
            return False
    return True


def _run_check(job: StoreCheckJob, address, lat, lng, items) -> None:
    try:
        _check(job, address, lat, lng, items)
        job.status = "done"
    except StoreCheckError as error:
        job.error = str(error)
        job.status = "failed"
    except Exception:
        logger.exception("Store check of %s failed", job.storeName)
        job.error = "The store check failed unexpectedly; see the backend log."
        job.status = "failed"
    finally:
        job.finishedAt = time.time()


def _zip_code(address: str | None) -> str | None:
    match = _ZIP_IN_ADDRESS.search(address or "")
    return match.group(1) if match else None


def _check(job: StoreCheckJob, address, lat, lng, items) -> None:
    # Imported here so the API still starts before browser-use and anthropic are installed.
    from store_adapters.browser_agent.query_variants import QueryVariantError, similar_queries
    from store_adapters.browser_agent.store_search import search_store, site_domain

    try:
        branch = locate_branch(job.storeName, address, lat, lng)
    except (RuntimeError, httpx.HTTPError) as error:
        raise StoreCheckError(f"Couldn't look up the store on Google Maps: {error}") from None
    if branch is None:
        raise StoreCheckError(f"Couldn't find this {job.storeName} on Google Maps.")
    if not branch.get("website"):
        raise StoreCheckError(f"Google Maps lists no website for {branch['name']}.")
    if not branch.get("address"):
        raise StoreCheckError(f"Google Maps lists no address for {branch['name']}.")
    job.site = site_domain(branch["website"])

    texts = list(dict.fromkeys(search_text(item) for item in items))

    def phrasings(text: str) -> list[str]:
        try:
            return similar_queries(text, PHRASINGS_PER_ITEM)
        except QueryVariantError as error:
            logger.warning("Searching %r with the list's own words only: %s", text, error)
            return [text]

    with ThreadPoolExecutor(max_workers=min(4, len(texts))) as pool:
        searches = dict(zip(texts, pool.map(phrasings, texts)))

    run = asyncio.run(search_store(
        branch["website"],
        _zip_code(branch["address"]),
        searches,
        store_address=branch["address"],
        results_per_query=RESULTS_PER_SEARCH,
        max_steps=min(200, 20 + 10 * len(texts)),
    ))
    results = run.results
    if results is None:
        detail = f": {run.error}" if run.error else ""
        raise StoreCheckError(f"The check of {job.site} didn't finish ({run.status}){detail}.")
    if not results.store_set:
        notes = f" {results.notes}" if results.notes else ""
        raise StoreCheckError(f"Couldn't choose the {branch['name']} store on {job.site}.{notes}")

    reported = {_normalize(entry.item): entry for entry in results.items}
    checked_at = time.time()
    entries = {}
    for item in items:
        text = search_text(item)
        entry = reported.get(_normalize(text))
        if entry is None:
            continue  # the agent didn't report this item: the comparison keeps Google Shopping's data
        entries[item_key(item)] = {
            "checkedAt": checked_at,
            "phrasings": searches[text],
            "queryUsed": entry.query_used,
            "results": [result.model_dump() for result in entry.results] if entry.query_used else [],
        }
    if not entries:
        raise StoreCheckError(f"The check of {job.site} reported none of your items.")

    _save_check(job.storeName, lat, lng, {
        "storeName": job.storeName,
        "site": job.site,
        "branchName": results.store_name or branch["name"],
        "branchAddress": results.store_address or branch["address"],
        "notes": results.notes,
        "checkedAt": checked_at,
    }, entries)
