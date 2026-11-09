import requests


def search_groceries(product, location, api_key):
    """Search Google Shopping and return product listings."""

    parameters = {
        "engine": "google_shopping",
        "q": product,
        "location": location,
        "gl": "us",
        "hl": "en",
        "api_key": api_key,
    }

    try:
        response = requests.get(
            "https://serpapi.com/search.json",
            params=parameters,
            timeout=30,
        )
    except requests.RequestException:
        raise RuntimeError("Could not connect to SerpApi.") from None

    if response.status_code != 200:
        raise RuntimeError(
            f"SerpApi returned HTTP {response.status_code}. "
            "Check your API key and account quota."
        )

    try:
        data = response.json()
    except ValueError:
        raise RuntimeError("SerpApi returned an unreadable response.") from None

    if data.get("error"):
        raise RuntimeError(
            "SerpApi reported an error. Check your dashboard "
            "and search parameters."
        )

    return data.get("shopping_results", [])


if __name__ == "__main__":
    #TODO i put own api key in rn
    api_key = "d98b847728a11f65e13bc78f5b1c9152fe385d8ed17c96b5d6bf13911665eb8c"

    if not api_key:
        raise SystemExit("An API key is required.")

    product = input("Product, including brand and size: ").strip()

    if not product:
        raise SystemExit("A product search is required.")

    try:
        results = search_groceries(
            product,
            "Boston, Massachusetts, United States",
            api_key,
        )
    except RuntimeError as error:
        raise SystemExit(str(error)) from None

    if not results:
        print("No product listings found.")

    for item in results[:10]:
        print(f"\nProduct: {item.get('title', 'Unknown')}")
        print(f"Retailer: {item.get('source', 'Unknown')}")
        print(f"Listed price: {item.get('price', 'Unknown')}")
        print(f"Details: {item.get('extensions', [])}")
        print(f"Link: {item.get('product_link', 'Unavailable')}")
        print("Local inventory: not yet verified")