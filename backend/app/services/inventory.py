#level raw

def compare_stores(
    grocery_list,
    stores,
    max_price=45,
    max_distance=10,
    sort_by="price",
    require_all=True,
):
    """
    ex. grocery_list: {"milk": 1, "eggs": 1, "bread": 2}
    By default only returns stores that can fill the entire list.

    require_all=False also keeps stores that carry part of the list; their
    missing products are listed and they sort after full-list stores.
    Pass None for max_price / max_distance to skip that filter. A store whose
    distance is None (online-only) is dropped whenever max_distance is set.
    """
    # if sort_by not in ("price", "distance"):
    #     raise ValueError("sort_by must be 'price' or 'distance'")

    # if not grocery_list:
    #     raise ValueError("The grocery list cannot be empty")

    # if max_price < 0 or max_distance < 0:
    #     raise ValueError("Budget and distance cannot be negative")

    # for quantity in grocery_list.values():
    #     if type(quantity) is not int or quantity <= 0:
    #         raise ValueError("Quantities must be positive integers")

    results = []

    for store in stores:
        distance = store.get("distance")
        if max_distance is not None and (distance is None or distance > max_distance):
            continue

        total_cents = 0
        lines = []
        missing = []

        for product, quantity in grocery_list.items():
            inventory_item = store["inventory"].get(product)

            if inventory_item is None or inventory_item["availability"] != "in_stock":
                missing.append(product)
                continue

            line_cents = inventory_item["price_cents"] * quantity
            total_cents += line_cents
            lines.append({**inventory_item, "product": product, "quantity": quantity, "line_cents": line_cents})

        if missing and (require_all or not lines):
            continue

        total_price = total_cents / 100

        if max_price is not None and total_price > max_price:
            continue

        results.append({
            "name": store["name"],
            "price": total_price,
            "distance": distance,
            "driveMinutes": store.get("driveMinutes"),
            "itemsFound": len(lines),
            "itemsTotal": len(grocery_list),
            "missing": missing,
            "lines": lines,
        })

    def sort_key(store):
        # Most complete list first, then the chosen metric; unknown values last.
        value = store[sort_by]
        return (-store["itemsFound"], value is None, value or 0)

    return sorted(results, key=sort_key)


if __name__ == "__main__":
    stores = [
        {
            "name": "Star Market",
            "distance": 5.1,
            "driveMinutes": 17,
            "inventory": {
                "milk": {"price_cents": 429, "availability": "in_stock"},
                "eggs": {"price_cents": 399, "availability": "in_stock"},
                "bread": {"price_cents": 299, "availability": "in_stock"},
            },
        },
        {
            "name": "Target",
            "distance": 0.6,
            "driveMinutes": 3,
            "inventory": {
                "milk": {"price_cents": 439, "availability": "in_stock"},
                "eggs": {"price_cents": 419, "availability": "in_stock"},
                "bread": {"price_cents": 329, "availability": "in_stock"},
            },
        },
    ]

    grocery_list = {"milk": 1, "eggs": 1, "bread": 2}

    results = compare_stores(
        grocery_list,
        stores,
        max_price=30,
        max_distance=1,
        sort_by="price",
    )

    for store in results:
        print(
            f"{store['name']}: ${store['price']:.2f}, "
            f"{store['distance']} miles"
        )
