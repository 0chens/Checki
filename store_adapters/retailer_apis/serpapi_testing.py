"""Quick command-line check of the SerpApi Google Shopping search.

Run from the repo root:
    python -m store_adapters.retailer_apis.serpapi_testing

Reads SERPAPI_API_KEY from the environment or the repo's .env file.
"""

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(REPO_ROOT))

from store_adapters.retailer_apis.serpapi_client import (  # noqa: E402
    SerpApiError,
    parse_nearby,
    search_groceries,
)


def load_api_key():
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO_ROOT / ".env")
    except ImportError:
        pass
    return os.getenv("SERPAPI_API_KEY", "").strip()


if __name__ == "__main__":
    api_key = load_api_key()

    if not api_key:
        raise SystemExit("Set SERPAPI_API_KEY in the repo's .env file.")

    product = input("Product, including brand and size: ").strip()

    if not product:
        raise SystemExit("A product search is required.")

    try:
        results = search_groceries(
            product,
            "Boston,Massachusetts,United States",
            api_key,
        )
    except SerpApiError as error:
        raise SystemExit(str(error)) from None

    if not results:
        print("No product listings found.")

    for item in results[:10]:
        is_local, distance = parse_nearby(item.get("extensions"))
        if distance is not None:
            local = f"nearby, {distance} mi"
        else:
            local = "nearby" if is_local else "online only"
        print(f"\nProduct: {item.get('title', 'Unknown')}")
        print(f"Retailer: {item.get('source', 'Unknown')}")
        print(f"Listed price: {item.get('price', 'Unknown')}")
        print(f"Details: {item.get('extensions', [])}")
        print(f"Link: {item.get('product_link', 'Unavailable')}")
        print(f"Local inventory: {local}")
