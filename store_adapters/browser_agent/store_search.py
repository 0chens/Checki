"""Search one grocery store's own website with a Browser Use agent.

The agent sets the site to the store nearest a ZIP code, then searches each item
with its phrasings in order (the user's words first, then the similar phrasings
from ``query_variants``) and reports the top results for the phrasing that
worked. It never decides which result is "the same product": Checki does that
with the same title matching it uses for Google Shopping.

One agent run per store. Needs BROWSER_USE_API_KEY: it pays for the agent's
model (bu-4.0) and, unless ``local_browser`` is set, a Browser Use cloud browser.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from browser_use import Agent, Browser
from pydantic import BaseModel, Field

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


@dataclass
class StoreRun:
    site: str
    status: str  # Browser Use run status: completed | max_steps | timeout | error
    results: StoreResults | None
    steps: int
    duration_s: float
    model_cost_usd: float | None  # the agent's model only; browser and proxy time are billed separately
    error: str | None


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
) -> str:
    """The agent's instructions. ``searches`` maps each item to its phrasings, the user's own words
    first. The store is the branch at ``store_address`` when given, else the one nearest ``zip_code``."""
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
        f"(the store for in-store shopping or pickup, not a delivery address).{delivery_zip}",
        "2. For each item below, search the site with its phrasings in the order given. Start with the "
        "first. Move to the next phrasing only if none of the top results is that item. Stop at the "
        "first phrasing that finds it.",
        f"3. For that phrasing, record up to {results_per_query} top results in the order the site lists "
        "them: name, price, unit price, size, stock status at the chosen store, and link. Use the price "
        "for the chosen store. If the page doesn't show stock status, use 'unknown'.",
        "",
        "Items, with phrasings in order:",
    ]
    for item, phrasings in searches.items():
        lines.append(f'- "{item}": ' + "; ".join(f'"{phrasing}"' for phrasing in phrasings))
    return "\n".join(lines)


async def search_store(
    site: str,
    zip_code: str | None,
    searches: dict[str, list[str]],
    *,
    store_address: str | None = None,
    results_per_query: int = 5,
    max_steps: int = 60,
    local_browser: bool = False,
) -> StoreRun:
    """Run one agent on one store's website. Errors come back in StoreRun, not raised."""
    browser = Browser(
        "chromium" if local_browser else "cloud",
        # Only this store's site, e.g. target.com and www.target.com.
        allowed_domains=[f"*.{site_domain(site)}"],
    )
    agent = Agent(
        build_task(site, zip_code, searches, results_per_query, store_address),
        browser=browser,
        output_model_schema=StoreResults,
        # Checki checks the results itself, so skip Browser Use's extra judging call.
        judge=False,
    )
    result = await agent.run(max_steps=max_steps)
    return StoreRun(
        site=site,
        status=result.status,
        results=result.structured_output,
        steps=result.steps,
        duration_s=result.duration_s,
        model_cost_usd=result.cost_usd,
        error=result.error,
    )
