"""Check a compared store's own website for that branch's price and stock.

The compare page asks for one store at a time, because a check runs a Browser
Use agent in a cloud browser for a few minutes and costs Browser Use credits.
A check:

1. finds the store's branch near the user (``store_roster.find_branch``: its
   entry in the nearby-store roster, else a Google Places lookup), for its
   website and address;
2. reuses every list item that branch's website was checked for in the last
   6 hours, and searches only the rest; when nothing is left, no browser opens;
3. takes each remaining item's phrasings from the grocery dictionary, or from
   Claude when the dictionary has none (query_variants);
4. runs one Browser Use agent on the store's website, which sets the site to
   that branch and searches each item with the list's own words first
   (store_search).

Results are saved in Checki's database per branch (its Google Places place ID)
and item, so milk checked at one Target is reused for 6 hours by anyone whose
comparison includes that Target, whatever else is on their list. The comparison
(comparison.py) reads them and, for that store, uses the website's price and
stock, picked with the same matching rules it applies to Google Shopping listings.

Checks run in background threads. Their status lives in memory, so a server
restart forgets running checks; saved results stay in the database.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import httpx

import storage
from backend.app.services.store_roster import find_branch, nearby_chains

logger = logging.getLogger(__name__)

CHECK_TTL_SECONDS = 6 * 60 * 60  # same as Google Shopping prices
PHRASINGS_PER_ITEM = 3
RESULTS_PER_SEARCH = 5
FINISHED_JOB_TTL_SECONDS = 60 * 60

_ITEM_KIND = "store_check_item"  # key: "<place id>|<item key>"
_BRANCH_KIND = "store_check_branch"  # key: "<place id>"

# "100 Cambridge St, Boston, MA 02114, USA" -> "02114"
_ZIP_IN_ADDRESS = re.compile(r",\s*[A-Z]{2}\s+(\d{5})(?:-\d{4})?\b")


class StoreCheckError(RuntimeError):
    """A check that couldn't run or didn't finish. The message is shown to the user."""


def is_configured() -> bool:
    """Checks need Browser Use (the agent and its browser) and Google Places (the branch and its website).
    Claude's similar phrasings are optional: without ANTHROPIC_API_KEY the dictionary's or the list's own words are used.
    Off on serverless hosts (Vercel): a check runs for minutes after its request returns, and its
    progress is kept in this process's memory, so it needs a server that stays up."""
    if not storage.background_work_allowed():
        return False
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

def load_check(branch_id: str) -> dict | None:
    """This branch's saved website check with only the items checked in the last
    6 hours, or None. Items: {item_key: {checkedAt, phrasings, queryUsed, results}}."""
    prefix = f"{branch_id}|"
    items = {
        key[len(prefix):]: entry
        for key, (entry, _) in storage.get_prefix(_ITEM_KIND, prefix, CHECK_TTL_SECONDS).items()
    }
    details = storage.get(_BRANCH_KIND, branch_id, CHECK_TTL_SECONDS)
    if not items or details is None:
        return None
    return {**details[0], "items": items}


def _save_check(branch_id: str, details: dict, entries: dict) -> None:
    storage.put(_BRANCH_KIND, branch_id, details, details["checkedAt"])
    for key, entry in entries.items():
        storage.put(_ITEM_KIND, f"{branch_id}|{key}", entry, entry["checkedAt"])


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
    reusedItems: int = 0  # list items whose check from the last 6 hours was reused
    checkingItems: int = 0  # list items the website is searched for


_jobs: dict[str, StoreCheckJob] = {}
_jobs_lock = threading.Lock()
# A few stores at a time; Browser Use's free tier allows 10 browsers at once.
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="store-check")


def _finished_job(store_name: str, status: str, **fields) -> StoreCheckJob:
    now = time.time()
    job = StoreCheckJob(
        id=uuid.uuid4().hex, storeName=store_name, status=status, startedAt=now, key="", finishedAt=now, **fields
    )
    with _jobs_lock:
        _jobs[job.id] = job
    return job


def start_check(store_name: str, address: str | None, lat: float, lng: float, items) -> StoreCheckJob:
    """Check this store's website for the list items it wasn't checked for in the
    last 6 hours. Returns a finished job right away when every item was (no browser
    opens), or the same running check if one is already searching those items."""
    try:
        branch = _find_branch(store_name, address, lat, lng)
    except StoreCheckError as error:
        return _finished_job(store_name, "failed", error=str(error))

    by_key = {item_key(item): item for item in items}
    saved = load_check(branch["placeId"])
    fresh = set(saved["items"]) if saved else set()
    stale = [item for key, item in by_key.items() if key not in fresh]
    reused = len(by_key) - len(stale)
    if not stale:
        return _finished_job(store_name, "done", site=saved["site"], reusedItems=reused)

    key = branch["placeId"] + "|" + ",".join(sorted(item_key(item) for item in stale))
    now = time.time()
    with _jobs_lock:
        for job_id, job in list(_jobs.items()):
            if job.finishedAt and now - job.finishedAt > FINISHED_JOB_TTL_SECONDS:
                del _jobs[job_id]
            elif job.key == key and job.status == "running":
                return job
        job = StoreCheckJob(
            id=uuid.uuid4().hex, storeName=store_name, status="running", startedAt=now, key=key,
            reusedItems=reused, checkingItems=len(stale),
        )
        _jobs[job.id] = job
    _pool.submit(_run_check, job, branch, stale)
    return job


def get_job(job_id: str) -> StoreCheckJob | None:
    return _jobs.get(job_id)


def _run_check(job: StoreCheckJob, branch: dict, items) -> None:
    try:
        _check(job, branch, items)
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


def _find_branch(store_name: str, address: str | None, lat: float, lng: float) -> dict:
    """The branch to check, with the website and address a check needs."""
    try:
        branch = find_branch(store_name, address, lat, lng, nearby_chains(lat, lng))
    except (RuntimeError, httpx.HTTPError) as error:
        raise StoreCheckError(f"Couldn't look up the store on Google Maps: {error}") from None
    if branch is None:
        raise StoreCheckError(f"Couldn't find this {store_name} on Google Maps.")
    if not branch.get("website"):
        raise StoreCheckError(f"Google Maps lists no website for {branch['name']}.")
    if not branch.get("address"):
        raise StoreCheckError(f"Google Maps lists no address for {branch['name']}.")
    return branch


def _zip_code(address: str | None) -> str | None:
    match = _ZIP_IN_ADDRESS.search(address or "")
    return match.group(1) if match else None


def _check(job: StoreCheckJob, branch: dict, items) -> None:
    # Imported here so the API still starts before browser-use and anthropic are installed.
    from store_adapters.browser_agent.query_variants import QueryVariantError, similar_queries
    from store_adapters.browser_agent.store_search import search_store, site_domain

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
    storage.log_call("browser_use", "store_check", cached=False)
    results = run.results
    if run.partial:
        logger.warning("Check of %s stopped early (%s); keeping the %d item(s) it saved", job.site, run.status, len(results.items))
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

    _save_check(branch["placeId"], {
        "storeName": job.storeName,
        "site": job.site,
        "branchName": results.store_name or branch["name"],
        "branchAddress": results.store_address or branch["address"],
        "notes": results.notes,
        "checkedAt": checked_at,
    }, entries)
