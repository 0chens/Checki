"""Plan the cheapest shopping trip for a grocery list across a few stores.

Takes the compared stores (each with its price for the items it carries) and
picks up to ``max_stops`` stores, then buys each item at whichever of those
stores sells it for least. An item a store doesn't carry (or that its website
says is out of stock) is simply bought at the next-best store in the plan.

Plans are ranked by:
1. the most list items covered, then
2. the lowest price plus a cost for distance: each mile to a store counts as
   ``mile_cost`` dollars, so a second stop has to save more than it costs to drive.

Store sets are tried exhaustively. With at most 40 stores and 3 stops that is
about 10,000 sets, a few milliseconds.

Distance is each store's distance from the user, added up. It overestimates a
trip that chains stores together, but needs no store coordinates and treats
every plan the same way.
"""

from __future__ import annotations

from itertools import combinations

DEFAULT_MILE_COST = 0.5  # dollars per mile; roughly gas plus time for a short city drive


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _plan_for(stores, items, mile_cost, unknown_miles):
    """Buy each item at the cheapest store in `stores`. Returns the plan with its score."""
    stops = {store["name"]: [] for store in stores}
    missing = []
    for item in items:
        best = None
        for store in stores:
            line = store["lines"].get(item["id"])
            if line and (best is None or line["price"] < best[1]["price"]):
                best = (store, line)
        if best is None:
            missing.append(item["id"])
            continue
        store, line = best
        quantity = item["quantity"]
        stops[store["name"]].append({
            "itemId": item["id"],
            "title": line.get("title") or item["title"],
            "quantity": quantity,
            "price": line["price"],
            "lineTotal": round(line["price"] * quantity, 2),
        })

    # A store that ended up with nothing to buy isn't really a stop.
    used = [store for store in stores if stops[store["name"]]]
    total = round(sum(line["lineTotal"] for store in used for line in stops[store["name"]]), 2)
    miles = sum(store["distance"] if store["distance"] is not None else unknown_miles for store in used)
    plan = {
        "stops": [
            {
                "storeName": store["name"],
                "address": store.get("address"),
                "distance": store["distance"],
                "lat": store.get("lat"),
                "lng": store.get("lng"),
                "items": stops[store["name"]],
                "subtotal": round(sum(line["lineTotal"] for line in stops[store["name"]]), 2),
            }
            for store in used
        ],
        "total": total,
        "miles": round(miles, 1) if all(store["distance"] is not None for store in used) else None,
        "itemsFound": len(items) - len(missing),
        "itemsTotal": len(items),
        "missing": missing,
    }
    score = (len(missing), total + mile_cost * miles, len(used))
    return plan, score


def _best_plan(stores, items, max_stops, mile_cost, unknown_miles):
    best = None
    for size in range(1, min(max_stops, len(stores)) + 1):
        for group in combinations(stores, size):
            plan, score = _plan_for(group, items, mile_cost, unknown_miles)
            if plan["stops"] and (best is None or score < best[1]):
                best = (plan, score)
    return best[0] if best else None


def _summary(plan, single):
    """'Get 9 items at Stop & Shop ($42.17) and 2 items at Whole Foods ($11.48). Total: $53.65 plus 3.1 miles.
    Saves $8.20 compared with the best single store.'"""
    parts = []
    for stop in plan["stops"]:
        count = sum(line["quantity"] for line in stop["items"])
        parts.append(f"{count} {'item' if count == 1 else 'items'} at {stop['storeName']} ({_money(stop['subtotal'])})")
    text = "Get " + (", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]) + "."
    text += f" Total: {_money(plan['total'])}"
    text += f" plus {plan['miles']:.1f} miles." if plan["miles"] is not None else "."
    if plan["savings"] is not None and plan["savings"] > 0:
        text += f" Saves {_money(plan['savings'])} compared with the best single store."
    elif single and plan["itemsFound"] > single["itemsFound"]:
        extra = plan["itemsFound"] - single["itemsFound"]
        text += f" Gets {extra} more {'item' if extra == 1 else 'items'} than any single store."
    if plan["missing"]:
        count = len(plan["missing"])
        text += f" {count} {'item isn' if count == 1 else 'items aren'}'t sold at any of these stores."
    return text


def plan_trip(stores, items, max_stops=2, mile_cost=DEFAULT_MILE_COST):
    """The best trip of at most `max_stops` stores, the best single store for reference, and a
    one-line summary. `stores` are compared stores ({name, address, distance, lines: [{itemId,
    price, title}]}); `items` are list items ({id, title, quantity}). None if no store carries anything."""
    prepared = [
        {
            "name": store["name"],
            "address": store.get("address"),
            "distance": store.get("distance"),
            "lat": store.get("lat"),
            "lng": store.get("lng"),
            "lines": {line["itemId"]: line for line in store["lines"]},
        }
        for store in stores
        if store["lines"]
    ]
    if not prepared:
        return None
    # A store with no known distance counts as far as the farthest known one, so it isn't free to visit.
    known = [store["distance"] for store in prepared if store["distance"] is not None]
    unknown_miles = max(known, default=5.0)

    plan = _best_plan(prepared, items, max_stops, mile_cost, unknown_miles)
    single = _best_plan(prepared, items, 1, mile_cost, unknown_miles)
    single_summary = (
        {"storeName": single["stops"][0]["storeName"], "total": single["total"], "itemsFound": single["itemsFound"]}
        if single else None
    )
    # Savings only make sense against a single store that gets the same items.
    same_items = single and single["itemsFound"] == plan["itemsFound"]
    plan["savings"] = round(single["total"] - plan["total"], 2) if same_items else None
    plan["singleStore"] = single_summary
    plan["maxStops"] = max_stops
    plan["mileCost"] = mile_cost
    plan["summary"] = _summary(plan, single_summary)
    return plan
