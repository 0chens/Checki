"""Run a store check on Browser Use's own servers (Cloud API v4 "runs").

The browser-use library (``store_search``) runs the agent in this process, so a check
needs a server that stays up for its few minutes. Serverless hosts like Vercel stop a
function once it answers, so there the agent runs at Browser Use instead: Checki
starts a run, keeps its id, and asks for its status each time the page polls.

Same task, same answer shape (``StoreResults`` as the run's JSON Schema), same
BROWSER_USE_API_KEY. Docs: https://docs.browser-use.com/cloud/api-v4/runs/create-run.md
"""

from __future__ import annotations

import os

import httpx

from store_adapters.browser_agent.store_search import StoreResults

API_URL = "https://api.browser-use.com/api/v4"
# The hosted agent's presets; anything else in STORE_CHECKS_MODEL (a Pydantic AI model
# string for the library) falls back to bu-fast, the cheap fast one.
HOSTED_MODELS = {"bu-ultrafast", "bu-fast", "bu-4.0-mini", "bu-4.0", "bu-4.0-pro"}
# A run stops once its model and search charges reach this, whatever happens.
MAX_COST_USD = float(os.getenv("STORE_CHECKS_MAX_COST_USD", "") or 1)

RUNNING = {"queued", "dispatching", "running"}


class CloudRunError(RuntimeError):
    """Browser Use refused or lost the run. The message is shown to the user."""


def _headers() -> dict[str, str]:
    key = os.getenv("BROWSER_USE_API_KEY", "").strip()
    if not key:
        raise CloudRunError("BROWSER_USE_API_KEY is not set.")
    return {"X-Browser-Use-API-Key": key}


def model() -> str:
    chosen = os.getenv("STORE_CHECKS_MODEL", "").strip()
    return chosen if chosen in HOSTED_MODELS else "bu-fast"


def start_run(task: str, proxy_country: str | None) -> str:
    """Start the agent on ``task``; returns the run's id. ``proxy_country`` None = no
    residential proxy (cheaper; most grocery sites allow it)."""
    body = {
        "task": task,
        "model": model(),
        "outputSchema": StoreResults.model_json_schema(),
        "browserSettings": {"proxyCountryCode": proxy_country},
        "maxCostUsd": MAX_COST_USD,
    }
    try:
        response = httpx.post(f"{API_URL}/runs", json=body, headers=_headers(), timeout=30)
    except httpx.HTTPError as error:
        raise CloudRunError(f"Couldn't reach Browser Use: {error}") from None
    if response.status_code == 402:
        raise CloudRunError("Browser Use is out of credits for store checks.")
    if response.status_code == 429:
        raise CloudRunError("Too many store checks are running; try again in a minute.")
    if response.status_code >= 400:
        raise CloudRunError(f"Browser Use refused the check ({response.status_code}): {response.text[:300]}")
    return response.json()["id"]


def get_run(run_id: str) -> dict:
    """The run as Browser Use reports it: ``status`` (queued, dispatching, running,
    completed, failed, cancelled), ``output`` (our JSON once completed), ``error``."""
    try:
        response = httpx.get(f"{API_URL}/runs/{run_id}", headers=_headers(), timeout=20)
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise CloudRunError(f"Couldn't get the check's status from Browser Use: {error}") from None
    return response.json()


def cancel_run(run_id: str) -> None:
    """Best effort: a run left going would keep billing until its cost cap."""
    try:
        httpx.post(f"{API_URL}/runs/{run_id}/cancel", headers=_headers(), timeout=10)
    except (httpx.HTTPError, CloudRunError):
        pass
