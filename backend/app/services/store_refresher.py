"""Keep stores' website prices and stock up to date without anyone pressing a button.

A store website check (``store_checks``) is a Browser Use agent that reads one
store branch's own website for a grocery list. On its own it only runs when
someone clicks "Check price and stock" on the compare page. This module runs it
automatically, in two ways:

1. Auto-check: every comparison starts checks of its best few stores
   (STORE_CHECKS_AUTO_STORES, default 2) that have no recent check.
2. Refresher: a background thread wakes up every STORE_REFRESH_INTERVAL_MINUTES
   (default 15) and re-checks "watched" stores before their saved check expires.
   A store is watched once it has been checked (automatically or by hand) and
   stays watched while someone compares it again within STORE_WATCH_DAYS
   (default 2).

Every automatic check costs Browser Use credits, so all of them together are
capped at STORE_CHECKS_DAILY_LIMIT per day (default 20). Checks people start by
hand are never blocked, but they count toward the limit. A store is not checked
again by the auto-check or refresher within STORE_REFRESH_AFTER_HOURS (default 5,
before the 6-hour expiry), even if its last check failed, so a broken store can't
use up the day's checks.

Run one refresh pass from the command line (for example from cron):
    python -m backend.app.services.store_refresher
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import date
from pathlib import Path

from backend.app.services import store_checks

logger = logging.getLogger(__name__)


def _env_number(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").strip() or default)
    except ValueError:
        logger.warning("%s must be a number; using %s", name, default)
        return default


def auto_stores() -> int:
    return int(_env_number("STORE_CHECKS_AUTO_STORES", 2))


def daily_limit() -> int:
    return int(_env_number("STORE_CHECKS_DAILY_LIMIT", 20))


def refresh_after_seconds() -> float:
    return _env_number("STORE_REFRESH_AFTER_HOURS", 5) * 60 * 60


def interval_seconds() -> float:
    return max(60.0, _env_number("STORE_REFRESH_INTERVAL_MINUTES", 15) * 60)


def watch_seconds() -> float:
    return _env_number("STORE_WATCH_DAYS", 2) * 24 * 60 * 60


def is_enabled() -> bool:
    """Automatic checks run when store checks are configured, unless STORE_REFRESH=off."""
    switched_off = os.getenv("STORE_REFRESH", "").strip().lower() in {"off", "0", "false", "no"}
    return store_checks.is_configured() and not switched_off


# --------------------------------------------------------------------------
# Saved state: the watched stores and how many checks ran today
# --------------------------------------------------------------------------

_state_lock = threading.Lock()


def _state_path() -> Path:
    return store_checks._cache_dir() / "refresher.json"


def _read_state() -> dict:
    try:
        state = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state.setdefault("watched", {})
    state.setdefault("usage", {"day": None, "count": 0})
    if state["usage"].get("day") != date.today().isoformat():
        state["usage"] = {"day": date.today().isoformat(), "count": 0}
    return state


def _write_state(state: dict) -> None:
    path = _state_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
    except OSError as error:
        logger.warning("Couldn't save the store refresher's state: %s", error)


def _item_dict(item) -> dict:
    return item.model_dump() if hasattr(item, "model_dump") else dict(item)


class _Item:
    """A saved list item, shaped like the API's CompareItem for store_checks."""

    def __init__(self, data: dict):
        self.id = data["id"]
        self.query = data["query"]
        self.title = data["title"]
        self.quantity = data.get("quantity", 1)
        self.price = data.get("price")
        self.anyBrand = data.get("anyBrand", False)

    def model_dump(self) -> dict:
        return dict(vars(self))


def _remember(state: dict, store_name, address, lat, lng, items, *, started: bool) -> None:
    """Watch this store for these items; `started` records that a check of it just began."""
    key = store_checks.check_key(store_name, lat, lng, items)
    now = time.time()
    entry = state["watched"].setdefault(key, {
        "storeName": store_name,
        "address": address,
        "lat": lat,
        "lng": lng,
        "items": [_item_dict(item) for item in items],
        "lastStartedAt": None,
    })
    entry["address"] = address or entry.get("address")
    entry["lastWantedAt"] = now
    if started:
        entry["lastStartedAt"] = now
        state["usage"]["count"] += 1


def _due(state: dict, store_name, lat, lng, items) -> bool:
    """Whether an automatic check of this store for these items should start now."""
    if store_checks.running_job(store_name, lat, lng):
        return False
    key = store_checks.check_key(store_name, lat, lng, items)
    last = state["watched"].get(key, {}).get("lastStartedAt")
    if last and time.time() - last < refresh_after_seconds():
        return False
    return not store_checks.is_fresh(store_name, lat, lng, items, refresh_after_seconds())


def _start_if_due(state: dict, store_name, address, lat, lng, items, reason: str):
    """Start one automatic check if it's due and the day's limit allows. Call with _state_lock held."""
    if not _due(state, store_name, lat, lng, items):
        return None
    if state["usage"]["count"] >= daily_limit():
        logger.info("Skipped %s check of %s: daily limit of %d reached", reason, store_name, daily_limit())
        return None
    job = store_checks.start_check(store_name, address, lat, lng, items)
    _remember(state, store_name, address, lat, lng, items, started=True)
    logger.info("Started %s check of %s (%s)", reason, store_name, job.id)
    return job


# --------------------------------------------------------------------------
# Hooks for the API
# --------------------------------------------------------------------------

def record_manual_check(store_name, address, lat, lng, items) -> None:
    """A check someone started by hand: watch the store so it stays fresh."""
    with _state_lock:
        state = _read_state()
        _remember(state, store_name, address, lat, lng, items, started=True)
        _write_state(state)


def after_comparison(stores: list[dict], items, lat, lng) -> None:
    """Called with each comparison's ranked stores. Starts checks of the best few, keeps
    already-watched stores watched, and adds each store's running check to its result
    as ``runningCheck`` so the page can show it."""
    if lat is None or lng is None or not is_enabled():
        return
    with _state_lock:
        state = _read_state()
        for rank, store in enumerate(stores):
            key = store_checks.check_key(store["name"], lat, lng, items)
            if key in state["watched"]:
                _remember(state, store["name"], store.get("address"), lat, lng, items, started=False)
            if rank < auto_stores():
                _start_if_due(state, store["name"], store.get("address"), lat, lng, items, "auto")
        _write_state(state)

    for store in stores:
        job = store_checks.running_job(store["name"], lat, lng)
        store["runningCheck"] = {"id": job.id, "site": job.site} if job else None


def refresh_once() -> list[store_checks.StoreCheckJob]:
    """One pass: re-check every watched store that is due, oldest check first. Forgets
    stores nobody has compared within STORE_WATCH_DAYS."""
    if not is_enabled():
        return []
    started = []
    with _state_lock:
        state = _read_state()
        now = time.time()
        state["watched"] = {
            key: entry for key, entry in state["watched"].items()
            if now - entry.get("lastWantedAt", 0) <= watch_seconds()
        }
        for entry in sorted(state["watched"].values(), key=lambda entry: entry.get("lastStartedAt") or 0):
            items = [_Item(item) for item in entry["items"]]
            job = _start_if_due(
                state, entry["storeName"], entry.get("address"), entry["lat"], entry["lng"], items, "refresh"
            )
            if job:
                started.append(job)
        _write_state(state)
    return started


def status() -> dict:
    """What the refresher is doing, for /api/health."""
    with _state_lock:
        state = _read_state()
    return {
        "enabled": is_enabled(),
        "autoStores": auto_stores(),
        "dailyLimit": daily_limit(),
        "checksToday": state["usage"]["count"],
        "watchedStores": len(state["watched"]),
        "refreshAfterHours": refresh_after_seconds() / 3600,
    }


# --------------------------------------------------------------------------
# Background thread
# --------------------------------------------------------------------------

_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop() -> None:
    while not _stop.wait(interval_seconds()):
        try:
            refresh_once()
        except Exception:
            logger.exception("Store refresh pass failed")


def start_background() -> None:
    """Start the refresher thread (once). Does nothing when automatic checks are off."""
    global _thread
    if not is_enabled() or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="store-refresher", daemon=True)
    _thread.start()
    logger.info("Store refresher started: every %.0f min, up to %d checks a day", interval_seconds() / 60, daily_limit())


def stop_background() -> None:
    _stop.set()


if __name__ == "__main__":
    import backend.app.core.config  # noqa: F401  (loads the repo-root .env)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not is_enabled():
        raise SystemExit("Automatic store checks are off: set BROWSER_USE_API_KEY and GOOGLE_PLACES_API_KEY in .env.")
    jobs = refresh_once()
    print(f"Started {len(jobs)} store check(s); {status()['checksToday']} used today.")
    while any(job.status == "running" for job in jobs):
        time.sleep(5)
    for job in jobs:
        print(f"- {job.storeName}: {job.status}{f' ({job.error})' if job.error else ''}")
