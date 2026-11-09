#level raw

def compare_stores(
    grocery_list,
    stores,
    max_price=45,
    max_distance=10,
    sort_by="price",
):
    """
    ex. grocery_list: {"milk": 1, "eggs": 1, "bread": 2}
    Only returns stores that can fill the entire list.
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
        if store["distance"] > max_distance:
            continue

        total_cents = 0

        for product, quantity in grocery_list.items():
            inventory_item = store["inventory"].get(product)

            if inventory_item is None:
                break

            if inventory_item["availability"] != "in_stock":
                break

            total_cents += inventory_item["price_cents"] * quantity

        else:
            # Runs only if every requested product was available.
            total_price = total_cents / 100

            if total_price <= max_price:
                results.append({
                    "name": store["name"],
                    "price": total_price,
                    "distance": store["distance"],
                    "driveMinutes": store["driveMinutes"],
                })

    return sorted(results, key=lambda store: store[sort_by])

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