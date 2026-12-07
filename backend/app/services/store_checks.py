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

Where the agent runs (``runs_hosted``):

* on a server that stays up (running locally), in background threads here, with the
  browser-use library; their status lives in memory, so a restart forgets running
  checks (saved results stay in the database);
* on serverless hosts (Vercel), which stop a function once it answers, on Browser
  Use's own servers (``cloud_runs``): the check's run id and status are saved in the
  database, and each status poll asks Browser Use how the run is doing. A site that
  blocks the browser is retried once with the residential proxy and remembered.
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
from pydantic import ValidationError

import storage
from backend.app.services.store_roster import find_branch, nearby_chains

logger = logging.getLogger(__name__)

CHECK_TTL_SECONDS = 6 * 60 * 60
PHRASINGS_PER_ITEM = 3
RESULTS_PER_SEARCH = 5
FINISHED_JOB_TTL_SECONDS = 60 * 60
HOSTED_TIMEOUT_SECONDS = 15 * 60  # a hosted run still going after this is cancelled
PROXY_SITE_TTL_SECONDS = 90 * 24 * 60 * 60

_ITEM_KIND = "store_check_item"  # key: "<place id>|<item key>"
_BRANCH_KIND = "store_check_branch"  # key: "<place id>"
_JOB_KIND = "store_check_job"  # hosted checks; key: job id
_RUNNING_KIND = "store_check_running"  # hosted checks; key: job key -> job id
_PROXY_SITE_KIND = "store_check_proxy_site"  # hosted checks; key: site domain

# "100 Cambridge St, Boston, MA 02114, USA" -> "02114"
_ZIP_IN_ADDRESS = re.compile(r",\s*[A-Z]{2}\s+(\d{5})(?:-\d{4})?\b")


class StoreCheckError(RuntimeError):
    """A check that couldn't run or didn't finish. The message is shown to the user."""


def runs_hosted() -> bool:
    """Whether checks run on Browser Use's servers rather than in this process: on serverless
    hosts, where a function stops once it answers. STORE_CHECKS_RUNNER=hosted or local overrides it."""
    runner = os.getenv("STORE_CHECKS_RUNNER", "").strip().lower()
    if runner in ("hosted", "local"):
        return runner == "hosted"
    return not storage.background_work_allowed()


def is_configured() -> bool:
    """Checks need Browser Use (the agent and its browser) and Google Places (the branch and its website).
    Claude's similar phrasings are optional: without ANTHROPIC_API_KEY the dictionary's or the list's own words are used.
    A check in this process runs for minutes after its request returns, so it needs a server that
    stays up; on serverless hosts checks run on Browser Use's servers instead (``runs_hosted``)."""
    if not runs_hosted() and not storage.background_work_allowed():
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
    if runs_hosted():
        return _start_hosted(store_name, branch, stale, key, reused)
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
    job = _jobs.get(job_id)
    if job is not None:
        return job
    saved = storage.get(_JOB_KIND, job_id, 24 * 60 * 60)  # a hosted check, any server's
    if saved is None:
        return None
    record = saved[0]
    if record["status"] == "running":
        record = _poll_hosted(record)
    return _job_of(record)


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


def _phrasings(texts: list[str]) -> dict[str, list[str]]:
    """Each item's phrasings to search, the list's own words first."""
    # Imported here so the API still starts before anthropic is installed.
    from store_adapters.browser_agent.query_variants import QueryVariantError, similar_queries

    def phrasings(text: str) -> list[str]:
        try:
            return similar_queries(text, PHRASINGS_PER_ITEM)
        except QueryVariantError as error:
            logger.warning("Searching %r with the list's own words only: %s", text, error)
            return [text]

    with ThreadPoolExecutor(max_workers=min(4, len(texts))) as pool:
        return dict(zip(texts, pool.map(phrasings, texts)))


def _check(job: StoreCheckJob, branch: dict, items) -> None:
    from store_adapters.browser_agent.store_search import search_store, site_domain

    job.site = site_domain(branch["website"])
    texts = list(dict.fromkeys(search_text(item) for item in items))
    searches = _phrasings(texts)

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
    _save_results(job.storeName, job.site, branch, [(search_text(item), item_key(item)) for item in items], searches, results)


def _save_results(store_name: str, site: str, branch: dict, pairs, searches: dict, results) -> None:
    """Save what the agent found, per branch and item. ``pairs``: each checked item's
    (search text, item key)."""
    if not results.store_set:
        notes = f" {results.notes}" if results.notes else ""
        raise StoreCheckError(f"Couldn't choose the {branch['name']} store on {site}.{notes}")

    reported = {_normalize(entry.item): entry for entry in results.items}
    checked_at = time.time()
    entries = {}
    for text, key in pairs:
        entry = reported.get(_normalize(text))
        if entry is None:
            continue  # the agent didn't report this item: the comparison keeps Google Shopping's data
        entries[key] = {
            "checkedAt": checked_at,
            "phrasings": searches[text],
            "queryUsed": entry.query_used,
            "results": [result.model_dump() for result in entry.results] if entry.query_used else [],
        }
    if not entries:
        raise StoreCheckError(f"The check of {site} reported none of your items.")

    _save_check(branch["placeId"], {
        "storeName": store_name,
        "site": site,
        "branchName": results.store_name or branch["name"],
        "branchAddress": results.store_address or branch["address"],
        "notes": results.notes,
        "checkedAt": checked_at,
    }, entries)


# --------------------------------------------------------------------------
# Hosted checks (Browser Use's servers; serverless hosts)
# --------------------------------------------------------------------------

_PUBLIC_FIELDS = ("id", "storeName", "status", "startedAt", "key", "site", "error", "finishedAt", "reusedItems", "checkingItems")


def _job_of(record: dict) -> StoreCheckJob:
    return StoreCheckJob(**{field: record.get(field) for field in _PUBLIC_FIELDS})


def _hosted_task(branch: dict, searches: dict) -> str:
    from store_adapters.browser_agent.store_search import build_task

    return build_task(
        branch["website"],
        _zip_code(branch["address"]),
        searches,
        RESULTS_PER_SEARCH,
        store_address=branch["address"],
        checkpoints=False,
    )


def _start_hosted(store_name: str, branch: dict, items, key: str, reused: int) -> StoreCheckJob:
    from store_adapters.browser_agent.cloud_runs import CloudRunError, start_run
    from store_adapters.browser_agent.store_search import PROXY_COUNTRY, site_domain

    # The same items at the same branch already being checked: that check.
    running = storage.get(_RUNNING_KIND, key, HOSTED_TIMEOUT_SECONDS)
    if running is not None:
        saved = storage.get(_JOB_KIND, running[0], HOSTED_TIMEOUT_SECONDS)
        if saved is not None and saved[0]["status"] == "running":
            return _job_of(saved[0])

    site = site_domain(branch["website"])
    pairs = list(dict.fromkeys((search_text(item), item_key(item)) for item in items))
    searches = _phrasings(list(dict.fromkeys(text for text, _ in pairs)))
    proxy = PROXY_COUNTRY if storage.get(_PROXY_SITE_KIND, site, PROXY_SITE_TTL_SECONDS) else None
    try:
        run_id = start_run(_hosted_task(branch, searches), proxy)
    except CloudRunError as error:
        return _finished_job(store_name, "failed", site=site, error=str(error), reusedItems=reused)
    storage.log_call("browser_use", "store_check", cached=False)

    record = {
        "id": uuid.uuid4().hex,
        "storeName": store_name,
        "status": "running",
        "startedAt": time.time(),
        "key": key,
        "site": site,
        "error": None,
        "finishedAt": None,
        "reusedItems": reused,
        "checkingItems": len(pairs),
        "runId": run_id,
        "proxy": proxy,
        "branch": {field: branch.get(field) for field in ("placeId", "name", "address", "website")},
        "pairs": pairs,
        "searches": searches,
    }
    storage.put(_JOB_KIND, record["id"], record)
    storage.put(_RUNNING_KIND, key, record["id"])
    return _job_of(record)


def _poll_hosted(record: dict) -> dict:
    """Ask Browser Use how the run is doing; once it's over, save its results (or why it
    failed) and the job's new status."""
    from store_adapters.browser_agent.cloud_runs import RUNNING, CloudRunError, cancel_run, get_run, start_run
    from store_adapters.browser_agent.store_search import PROXY_COUNTRY, StoreResults, blocked

    def finish(status: str, error: str | None = None) -> dict:
        record.update(status=status, error=error, finishedAt=time.time())
        storage.put(_JOB_KIND, record["id"], record)
        return record

    try:
        run = get_run(record["runId"])
    except CloudRunError as error:
        logger.warning("Status of store check %s: %s", record["id"], error)
        return record  # try again at the next poll
    status = run.get("status")
    if status in RUNNING:
        if time.time() - record["startedAt"] > HOSTED_TIMEOUT_SECONDS:
            cancel_run(record["runId"])
            return finish("failed", f"The check of {record['site']} took too long and was stopped.")
        return record

    results = None
    if status == "completed" and run.get("output") is not None:
        try:
            results = StoreResults.model_validate(run["output"])
        except ValidationError:
            logger.warning("Store check %s answered in an unexpected shape", record["id"])
    error = run.get("error")

    # Blocked without the residential proxy: once more with it, and remember the site.
    if record["proxy"] is None and blocked(results, error):
        storage.put(_PROXY_SITE_KIND, record["site"], True)
        try:
            run_id = start_run(_hosted_task(record["branch"], record["searches"]), PROXY_COUNTRY)
        except CloudRunError as start_error:
            return finish("failed", str(start_error))
        storage.log_call("browser_use", "store_check", cached=False)
        record.update(runId=run_id, proxy=PROXY_COUNTRY)
        storage.put(_JOB_KIND, record["id"], record)
        return record

    try:
        if results is None:
            detail = f": {error}" if error else ""
            raise StoreCheckError(f"The check of {record['site']} didn't finish ({status}){detail}.")
        _save_results(
            record["storeName"], record["site"], record["branch"],
            [tuple(pair) for pair in record["pairs"]], record["searches"], results,
        )
    except StoreCheckError as failure:
        return finish("failed", str(failure))
    return finish("done")
