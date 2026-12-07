"""Command-line test of searching store websites with a Browser Use agent.

For each item, Claude writes a few similar phrasings (query_variants). Then one
agent per store sets the site to the store nearest the ZIP code and searches
each item, trying the user's words first. Checki picks the match from the
results with the same word matching it uses for Google Shopping.

Run from the repo root, e.g.:
    python -m store_adapters.browser_agent.browser_use_testing --zip 12345 \
        --site target.com --site stopandshop.com "2% milk half gallon" "large eggs dozen"

--dry-run prints the phrasings and the agent's instructions without opening a
browser. Needs BROWSER_USE_API_KEY (agent model + cloud browser) and, for the
similar phrasings, ANTHROPIC_API_KEY, both read from the repo's .env file.
Each run's raw results are saved under data/cache/browser_use/.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(REPO_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env")  # before browser_use reads BROWSER_USE_API_KEY
except ImportError:
    pass
# Browser Use otherwise reports the URLs visited and each run's result to its telemetry.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")

from backend.app.services.comparison import ANY_BRAND_COVERAGE  # noqa: E402
from store_adapters.browser_agent.query_variants import QueryVariantError, similar_queries  # noqa: E402
from store_adapters.browser_agent.store_search import (  # noqa: E402
    FoundProduct,
    StoreRun,
    build_task,
    search_store,
    site_domain,
)
from store_adapters.matching.product_match import query_coverage  # noqa: E402

RUNS_DIR = REPO_ROOT / "data" / "cache" / "browser_use"


def build_searches(items: list[str], variants: int) -> dict[str, list[str]]:
    """Each item mapped to its phrasings, the user's words first."""
    def phrasings(item: str) -> list[str]:
        try:
            return similar_queries(item, variants)
        except QueryVariantError as error:
            print(f'Searching "{item}" with your words only: {error}', file=sys.stderr)
            return [item]

    with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
        return dict(zip(items, pool.map(phrasings, items)))


def coverage(phrasings: list[str], title: str) -> float:
    """How well a result title matches the item: the best share of any phrasing's words it contains."""
    return max(query_coverage(phrasing, title) for phrasing in phrasings)


def match_label(phrasings: list[str], product: FoundProduct) -> str:
    """'exact': every word the user typed is in the title. 'similar': it matches a
    phrasing well enough to count (same rule as "any brand" items in the comparison)."""
    if query_coverage(phrasings[0], product.title) == 1.0:
        return "exact"
    if coverage(phrasings, product.title) >= ANY_BRAND_COVERAGE:
        return "similar"
    return "no match"


def pick_match(phrasings: list[str], results: list[FoundProduct]) -> FoundProduct | None:
    """The priced result that best matches the item and isn't out of stock at the
    chosen store; on a tie, the cheaper one."""
    matches = [
        product for product in results
        if product.price is not None
        and product.availability != "out_of_stock"
        and match_label(phrasings, product) != "no match"
    ]
    if not matches:
        return None
    return max(matches, key=lambda product: (coverage(phrasings, product.title), -product.price))


def save_run(run: StoreRun, zip_code: str, searches: dict[str, list[str]]) -> Path | None:
    path = RUNS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{site_domain(run.site)}.json"
    data = asdict(run)
    data["settings"] = asdict(run.settings) if run.settings else None
    data["results"] = run.results.model_dump() if run.results else None
    data.update(zip=zip_code, searches=searches)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        return None
    return path


def print_run(run: StoreRun, zip_code: str, searches: dict[str, list[str]]) -> None:
    print(f"\n=== {site_domain(run.site)} ===")
    cost = f"${run.model_cost_usd:.2f}" if run.model_cost_usd is not None else "unknown"
    settings = run.settings
    where = (
        "local browser, no browser charge"
        if settings and settings.browser == "local"
        else f"cloud browser, {f'{settings.proxy_used} residential proxy' if settings and settings.proxy_used else 'no proxy'}"
    )
    print(
        f"Run: {run.status}, {run.steps} steps, {run.duration_s:.0f}s, "
        f"model {settings.model if settings else '?'} cost {cost} ({where})"
    )
    if run.error:
        print(f"Error: {run.error}")
    if run.partial:
        print("Stopped early: these are the results it saved before stopping.")

    results = run.results
    if results is None:
        print("No results were delivered.")
        return
    if results.store_set:
        print(f"Store: {results.store_name or 'unnamed'}, {results.store_address or 'no address'} (ZIP {zip_code})")
    else:
        print(f"Store: NOT set for ZIP {zip_code}; prices may be the site's default store")
    if results.notes:
        print(f"Notes: {results.notes}")

    found = {entry.item: entry for entry in results.items}
    for item, phrasings in searches.items():
        print(f'\n"{item}"')
        entry = found.get(item)
        if entry is None or not entry.query_used:
            print("  Not found with any phrasing.")
            continue
        words = "your words" if entry.query_used.lower() == item.lower() else "similar phrasing"
        print(f'  Searched: "{entry.query_used}" ({words})')
        pick = pick_match(phrasings, entry.results)
        for product in entry.results:
            price = f"${product.price:.2f}" if product.price is not None else (product.price_text or "no price")
            marker = ">" if product is pick else " "
            details = ", ".join(part for part in (product.size, product.unit_price) if part)
            print(
                f"  {marker} {price:>8}  {product.availability:<12} {product.title}"
                f"{f' ({details})' if details else ''}  [{match_label(phrasings, product)}]"
            )
        if pick is None:
            print("  No result matched the item closely enough.")


async def run_sites(args, searches: dict[str, list[str]]) -> list[StoreRun | BaseException]:
    return await asyncio.gather(
        *(
            search_store(
                site,
                args.zip,
                searches,
                results_per_query=args.results,
                max_steps=args.max_steps,
                local_browser=True if args.local else False if args.cloud else None,
            )
            for site in args.site
        ),
        return_exceptions=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Search store websites for grocery items with a Browser Use agent.")
    parser.add_argument("items", nargs="+", help='Items to search for, e.g. "2%% milk half gallon"')
    parser.add_argument("--site", action="append", required=True, help="Store website, e.g. target.com (repeat for more stores)")
    parser.add_argument("--zip", required=True, help="ZIP code to pick the nearest store")
    parser.add_argument("--variants", type=int, default=3, help="Similar phrasings per item (0 = your words only). Default 3")
    parser.add_argument("--results", type=int, default=5, help="Results to record per search. Default 5")
    parser.add_argument("--max-steps", type=int, default=60, help="Agent step limit per store. Default 60")
    parser.add_argument("--local", action="store_true", help="Use a local headless Chromium (free, but grocery sites blocked it in testing)")
    parser.add_argument("--cloud", action="store_true", help="Use a Browser Use cloud browser (billed per minute; the default unless STORE_CHECKS_BROWSER=local)")
    parser.add_argument("--dry-run", action="store_true", help="Print the phrasings and agent instructions, then stop")
    args = parser.parse_args()

    if not args.dry_run and not os.getenv("BROWSER_USE_API_KEY", "").strip():
        raise SystemExit("Set BROWSER_USE_API_KEY in the repo's .env file (or use --dry-run).")

    searches = build_searches(args.items, args.variants)
    print("Phrasings, in the order the agent tries them:")
    for item, phrasings in searches.items():
        print(f'  "{item}": ' + "; ".join(f'"{phrasing}"' for phrasing in phrasings))

    if args.dry_run:
        print(f"\nAgent instructions for {args.site[0]}:\n")
        print(build_task(args.site[0], args.zip, searches, args.results))
        return

    print(f"\nSearching {len(args.site)} store website(s); this takes a few minutes...")
    for site, run in zip(args.site, asyncio.run(run_sites(args, searches))):
        if isinstance(run, BaseException):
            print(f"\n=== {site_domain(site)} ===\nThe agent could not start: {run}")
            continue
        print_run(run, args.zip, searches)
        saved = save_run(run, args.zip, searches)
        if saved:
            print(f"\nRaw results: {saved.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
