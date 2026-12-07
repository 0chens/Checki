"""Search one grocery store's own website with a Browser Use agent.

The agent sets the site to the store nearest a ZIP code, then searches each item
with its phrasings in order (the user's words first, then the similar phrasings
from ``query_variants``) and reports the top results for the phrasing that
worked. It never decides which result is "the same product": Checki does that
with the same title matching it uses for Google Shopping.

One agent run per store. Needs BROWSER_USE_API_KEY for Browser Use's models. Here the
agent runs in this process (the browser-use library, imported only when a check runs);
``cloud_runs`` runs the same task on Browser Use's own servers instead.

What a check costs is set in ``.env`` (see ``CheckSettings``). Measured on
target.com: the model is cents or less (bu-fast: $0.001 for 5 steps; bu-4.0:
$0.11 for 18), the cloud browser is $0.02-0.06 an hour, and the residential
proxy is $5 per GB of pages loaded, which was most of a $1 check. A direct
connection is $0.20 per GB.

* STORE_CHECKS_PROXY: ``auto`` (default) tries each site without the proxy and
  retries once with it only when the site blocks the browser, then remembers
  that site needs it (``data/cache/browser_use/proxy_sites.json``); ``off``
  never uses it; a country code such as ``us`` always does.
* STORE_CHECKS_MODEL: ``bu-fast`` (default, cheaper) or ``bu-4.0`` (the most
  capable). A Pydantic AI model string such as ``anthropic:<model id>`` uses
  that provider's key instead of Browser Use credits.
* STORE_CHECKS_BROWSER: ``cloud`` (default), a Browser Use cloud browser, or
  ``local``, a headless Chromium on this machine. Local costs nothing, but in
  testing Target, Stop & Shop and Whole Foods all blocked it.
* STORE_CHECKS_CLOUD_MINUTES: a cloud browser stops (and stops billing) after
  this many minutes even if Checki never stopped it (default 10).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

Availability = Literal["in_stock", "low_stock", "out_of_stock", "unknown"]


class FoundProduct(BaseModel):
    title: str = Field(description="Product name exactly as the store's search results show it")
    price: float | None = Field(description="Current price in dollars for one item as sold, e.g. 3.49; null if no price is shown")
    price_text: str | None = Field(description="The price as shown, e.g. '$3.49' or '2 for $5'")
    unit_price: str | None = Field(description="Unit price if shown, e.g. '$0.05/fl oz'")
    size: str | None = Field(description="Size or count if shown, e.g. '64 fl oz' or '12 ct'")
    availability: Availability = Field(description="Stock at the chosen store; 'unknown' if the site doesn't say")
    url: str | None = Field(description="Link to the product page")


class ItemResults(BaseModel):
    item: str = Field(description="The item exactly as written in the task")
    query_used: str | None = Field(description="The phrasing whose results are listed; null if no phrasing found the item")
    results: list[FoundProduct] = Field(description="Top results for query_used, in the order the site lists them")


class StoreResults(BaseModel):
    store_set: bool = Field(description="True if the site was set to a store near the ZIP code")
    store_name: str | None = Field(description="Name of the store branch the site was set to")
    store_address: str | None = Field(description="Address of that store branch")
    items: list[ItemResults]
    notes: str | None = Field(description="Anything that got in the way: a sign-in wall, a CAPTCHA, no store near the ZIP code")


PROXY_COUNTRY = "us"  # the residential proxy's country when a site needs one


@dataclass
class CheckSettings:
    browser: Literal["local", "cloud"]
    proxy: str  # "auto", "off", or a proxy country code to always use
    model: str
    cloud_minutes: int
    proxy_used: str | None = None  # the proxy the run actually used

    @classmethod
    def from_env(cls) -> CheckSettings:
        browser = os.getenv("STORE_CHECKS_BROWSER", "").strip().lower()
        proxy = os.getenv("STORE_CHECKS_PROXY", "").strip().lower() or "auto"
        try:
            minutes = int(os.getenv("STORE_CHECKS_CLOUD_MINUTES", "") or 10)
        except ValueError:
            minutes = 10
        return cls(
            browser="local" if browser == "local" else "cloud",
            proxy="off" if proxy in ("off", "none", "no", "0", "false") else proxy,
            model=os.getenv("STORE_CHECKS_MODEL", "").strip() or "bu-fast",
            cloud_minutes=max(1, min(240, minutes)),
        )


# --------------------------------------------------------------------------
# Sites that block the cloud browser without the residential proxy
# --------------------------------------------------------------------------

_PROXY_SITES = Path(__file__).resolve().parents[2] / "data" / "cache" / "browser_use" / "proxy_sites.json"
_BLOCK_WORDS = re.compile(
    r"block|verif|captcha|challenge|security|access denied|robot|bot\b|forbidden|something went wrong",
    re.IGNORECASE,
)


def _proxy_sites() -> set[str]:
    try:
        return set(json.loads(_PROXY_SITES.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


def _remember_proxy_site(site: str) -> None:
    try:
        _PROXY_SITES.parent.mkdir(parents=True, exist_ok=True)
        _PROXY_SITES.write_text(json.dumps(sorted(_proxy_sites() | {site})), encoding="utf-8")
    except OSError:
        pass


def was_blocked(run: StoreRun) -> bool:
    """The site stopped the browser (a bot check, a security block) before it found anything."""
    return blocked(run.results, run.error)


def blocked(results: StoreResults | None, error: str | None) -> bool:
    """``was_blocked`` for a run's results and error, wherever the agent ran."""
    if results and any(entry.results for entry in results.items):
        return False
    text = " ".join(filter(None, [results.notes if results else None, error]))
    return bool(_BLOCK_WORDS.search(text))


@dataclass
class StoreRun:
    site: str
    status: str  # Browser Use run status: completed | max_steps | timeout | error
    results: StoreResults | None
    steps: int
    duration_s: float
    model_cost_usd: float | None  # the agent's model only; a cloud browser and proxy are billed separately
    error: str | None
    partial: bool = False  # the run stopped early; `results` are what it saved before then
    settings: CheckSettings | None = None


def site_url(site: str) -> str:
    """'target.com' -> 'https://target.com'."""
    site = site.strip()
    return site if "://" in site else f"https://{site}"


def site_domain(site: str) -> str:
    """The store's main domain: 'https://www.target.com/x' and 'stores.target.com' -> 'target.com'."""
    host = urlsplit(site_url(site)).hostname or ""
    return ".".join(host.split(".")[-2:])


def build_task(
    site: str,
    zip_code: str | None,
    searches: dict[str, list[str]],
    results_per_query: int,
    store_address: str | None = None,
    checkpoints: bool = True,
) -> str:
    """The agent's instructions. ``searches`` maps each item to its phrasings, the user's own words
    first. The store is the branch at ``store_address`` when given, else the one nearest ``zip_code``.
    ``checkpoints``: the library agent's ``checkpoint`` call, which keeps what it found if it stops
    early; Browser Use's hosted agent has no such call."""
    if store_address:
        where = f"the store at {store_address}"
        if zip_code:
            where += f" (if the site doesn't list it, the store nearest ZIP code {zip_code})"
    else:
        where = f"the store nearest ZIP code {zip_code}"
    delivery_zip = (
        f" If the site also has a separate delivery ZIP code, set it to {zip_code} too." if zip_code else ""
    )
    lines = [
        f"Go to {site_url(site)}. This is a read-only price check; never sign in, create an account, "
        "add anything to a cart or check out.",
        "",
        f"1. Set the site to {where} with the site's store picker "
        f"(the store for in-store shopping or pickup, not a delivery address).{delivery_zip} If the site "
        "already shows that store (or another branch in the same neighborhood), keep it and skip the store "
        "picker. If the site shows a human-verification check or CAPTCHA, don't try to get past it: stop "
        "and say so in notes.",
        "2. For each item below, search the site with its phrasings in the order given. Start with the "
        "first. Move to the next phrasing only if none of the top results is that item. Stop at the "
        "first phrasing that finds it.",
        f"3. For that phrasing, record up to {results_per_query} top results in the order the site lists "
        "them: name, price, unit price, size, stock status at the chosen store, and link. Use the price "
        "for the chosen store. If the page doesn't show stock status, use 'unknown'.",
        (
            "4. After each item, save everything found so far, in the shape of the final answer (store_set, "
            "store_name, store_address, items, notes), with checkpoint('results.json', answer, partial=True), "
            "so nothing is lost if the run stops early. "
            if checkpoints
            else f"4. Stay on {site_domain(site)}. "
        )
        + "Be quick: use the site's search box and its results page, and open a product page only if the "
        "results page doesn't show the price.",
        "",
        "Items, with phrasings in order:",
    ]
    for item, phrasings in searches.items():
        lines.append(f'- "{item}": ' + "; ".join(f'"{phrasing}"' for phrasing in phrasings))
    return "\n".join(lines)


_PRODUCT_DEFAULTS = {"price": None, "price_text": None, "unit_price": None, "size": None, "availability": "unknown", "url": None}


def _partial_results(value) -> StoreResults | None:
    """The agent's last partial checkpoint as StoreResults, keeping every item that reads
    cleanly. Partial values needn't match the final schema, so missing fields get defaults."""
    if not isinstance(value, dict) or not isinstance(value.get("items"), list):
        return None
    items = []
    for entry in value["items"]:
        if not isinstance(entry, dict) or not (entry.get("query_used") or entry.get("results")):
            continue  # not searched yet: leave it out rather than report it "not found"
        try:
            items.append(ItemResults.model_validate({
                "query_used": None,
                **entry,
                "results": [{**_PRODUCT_DEFAULTS, **found} for found in entry.get("results") or [] if isinstance(found, dict)],
            }))
        except ValidationError:
            continue
    if not items:
        return None
    try:
        return StoreResults(
            store_set=bool(value.get("store_set", True)),
            store_name=value.get("store_name"),
            store_address=value.get("store_address"),
            items=items,
            notes=value.get("notes"),
        )
    except ValidationError:
        return None


async def search_store(
    site: str,
    zip_code: str | None,
    searches: dict[str, list[str]],
    *,
    store_address: str | None = None,
    results_per_query: int = 5,
    max_steps: int = 60,
    local_browser: bool | None = None,
    settings: CheckSettings | None = None,
) -> StoreRun:
    """Run one agent on one store's website. Errors come back in StoreRun, not raised.
    ``settings`` default to the .env ones; ``local_browser`` overrides their browser.

    With the proxy on "auto", a site is first tried without the residential proxy;
    if it blocks the browser, the check runs once more with the proxy and the site
    is remembered, so later checks of it go straight to the proxy."""
    settings = replace(settings or CheckSettings.from_env())
    if local_browser is not None:
        settings.browser = "local" if local_browser else "cloud"
    task = build_task(site, zip_code, searches, results_per_query, store_address)
    domain = site_domain(site)

    if settings.browser == "local" or settings.proxy == "off":
        proxy = None
    elif settings.proxy != "auto":
        proxy = settings.proxy
    else:
        proxy = PROXY_COUNTRY if domain in _proxy_sites() else None

    run = await _run_agent(site, task, settings, proxy, max_steps)
    if settings.browser == "cloud" and settings.proxy == "auto" and proxy is None and was_blocked(run):
        _remember_proxy_site(domain)
        retry = await _run_agent(site, task, settings, PROXY_COUNTRY, max_steps)
        costs = [run.model_cost_usd, retry.model_cost_usd]
        retry.model_cost_usd = None if None in costs else sum(costs)
        retry.steps += run.steps
        retry.duration_s += run.duration_s
        run = retry
    return run


async def _run_agent(site, task, settings: CheckSettings, proxy: str | None, max_steps: int) -> StoreRun:
    from browser_use import Agent, Browser  # only where checks run in this process

    settings = replace(settings, proxy_used=proxy)
    # Only this store's site, e.g. target.com and www.target.com.
    allowed = [f"*.{site_domain(site)}"]
    if settings.browser == "local":
        browser = Browser("chromium", headless=True, allowed_domains=allowed)
    else:
        browser = Browser(
            "cloud",
            cloud_proxy_country_code=proxy,
            cloud_timeout=settings.cloud_minutes,
            allowed_domains=allowed,
        )
    agent = Agent(
        task,
        llm=settings.model,
        browser=browser,
        output_model_schema=StoreResults,
        # Checki checks the results itself, so skip Browser Use's extra judging call.
        judge=False,
    )
    result = await agent.run(max_steps=max_steps)
    results, partial = result.structured_output, False
    if results is None and result.partial:
        # Stopped early (step limit, out of credits...): keep the items it had saved.
        results = _partial_results(result.partial)
        partial = results is not None
    return StoreRun(
        site=site,
        status=result.status,
        results=results,
        steps=result.steps,
        duration_s=result.duration_s,
        model_cost_usd=result.cost_usd,
        error=result.error,
        partial=partial,
        settings=settings,
    )
