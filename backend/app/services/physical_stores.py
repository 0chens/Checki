"""Decide which Google Shopping sellers are real stores you can walk into.

1. The seller must have local inventory: Google tags its listings "Nearby, 2 mi"
   or "Also nearby", which only physical stores can report.
2. Delivery apps and marketplace sellers are dropped, even when tagged nearby.
3. A "Nearby, 2 mi" tag is trusted. "Also nearby" with no distance is often a
   chain with no branch in the area, and website-named sellers are unclear, so
   both need a Google Maps lookup that finds a real shop before they count.

Grocery stores, convenience stores, pharmacies and big-box stores all pass;
the comparison page only shows stores that pass.
"""

import re

# Delivery apps and online-only retailers. Some get a "Nearby" tag because a
# local store fulfils the order, but you can't shop at them in person.
_ONLINE_SERVICES = re.compile(
    r"\b(instacart|uber\s?eats|doordash|go\s?puff|shipt|postmates|grubhub|mercato|"
    r"quicklly|fresh\s?direct|peapod|amazon|ebay|etsy|boxed|thrive\s?market|weee|"
    r"misfits\s?market|imperfect\s?foods|hungryroot|good\s?eggs|farmstead|milkman)\b",
    re.IGNORECASE,
)

# Third-party marketplace sellers, e.g. "Walmart - Atmada Nutrition".
_MARKETPLACE_SELLER = re.compile(
    r"^(walmart|amazon|ebay|target|kroger)\s+-\s+|\bseller\b",
    re.IGNORECASE,
)

# Sellers named like a website, e.g. "lifestylesin360.com".
_WEBSITE_NAME = re.compile(r"\.[a-z]{2,6}$", re.IGNORECASE)


def is_online_service(name: str) -> bool:
    """Delivery app, online-only retailer, or marketplace seller."""
    return bool(_ONLINE_SERVICES.search(name) or _MARKETPLACE_SELLER.search(name))


def looks_like_website(name: str) -> bool:
    return bool(_WEBSITE_NAME.search(name.strip()))


def is_store_candidate(name: str, has_local_inventory: bool) -> bool:
    """Could this seller be a brick-and-mortar store? (Rules 1 and 2.)"""
    return has_local_inventory and not is_online_service(name)


def needs_confirmation(name: str, shopping_distance: float | None) -> bool:
    """Must a Google Maps lookup find this store before it counts? (Rule 3.)"""
    return shopping_distance is None or looks_like_website(name)
