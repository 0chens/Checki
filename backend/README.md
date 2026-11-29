# Backend

FastAPI app that serves live grocery data from SerpApi (Google Shopping) to the
frontend.

## Run it

From the repo root (one-time setup first):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # macOS/Linux: .venv/bin/python
```

Put your keys in a `.env` file at the repo root (it is gitignored):

```
SERPAPI_API_KEY=your-key-here
# Store map: one Google key with Places API (New) and Routes API enabled
GOOGLE_PLACES_API_KEY=your-google-key
GOOGLE_DISTANCE_MATRIX_API_KEY=your-google-key
```

Then start the API on port 8000:

```bash
.venv/Scripts/python -m uvicorn backend.app.main:app --reload --reload-dir backend --reload-dir store_adapters --reload-dir integrations --timeout-graceful-shutdown 2 --port 8000
```

The frontend dev server proxies `/api` to it (see `frontend/vite.config.mts`).
Interactive docs: http://127.0.0.1:8000/docs

## Endpoints

| Method | Path | What it does | SerpApi cost |
| --- | --- | --- | --- |
| GET | `/api/health` | Is the key configured? | free |
| GET | `/api/locations?q=` | Location autocomplete | free |
| GET | `/api/products/search?q=&location=&lat=&lng=` | Google Shopping results from nearby physical stores, grouped by product (same store rules as `/api/compare`) | 1 search unless cached; up to `SERPAPI_MAX_STORE_LOOKUPS` Google Maps lookups to confirm stores |
| POST | `/api/compare` | Price the whole list at every nearby physical store | reuses cached searches; up to `SERPAPI_MAX_STORE_LOOKUPS` Google Maps lookups to confirm stores |
| POST | `/api/trip-plan` | Split the list across up to `maxStops` (1–3) of the compared stores for the lowest total, counting each mile as `mileCost` dollars (see "Trip plan" below) | none; uses only the stores sent |
| POST | `/api/stores/locate` | The compared stores' branches with phone and hours (Google Places Text Search), so the map shows the compare page's stores | none; one Google Places search per store |
| POST | `/api/travel` | Travel time and distance from `origin` to each store (Google Routes API) | none; uses Google Maps Platform usage |
## How a comparison works

1. Each list item remembers the search it came from. The comparison reuses that
   cached search, so pricing the list usually costs nothing.
2. For each store, the listing whose title best matches the picked product is
   chosen (`store_adapters/matching/product_match.py`). Items marked "any brand"
   take the store's cheapest listing that matches the search words instead.
   Listings over 3x the picked price (cases, multipacks) are ignored.
3. Only brick-and-mortar stores are compared: grocery, convenience, pharmacy
   and big-box stores (`app/services/physical_stores.py`). A seller counts when
   Google tags its listings with local inventory ("Nearby, 2 mi") and it isn't a
   delivery app (Instacart, DoorDash, Gopuff...) or marketplace seller
   ("Walmart - Some Seller"). Sellers tagged only "Also nearby" (no distance) or
   named like a website must also be found as a shop on Google Maps; the lookup
   gives their distance and address.
4. Distance comes from the "Nearby, 2 mi" tag or that Maps lookup
   (`integrations/distance_matrix/estimate.py` turns it into a drive-time estimate).
5. `app/services/inventory.py` `compare_stores` totals and ranks the stores.

## Trip plan

`app/services/trip_planner.py` takes the stores `/api/compare` returned (the
frontend sends back the ones within the user's distance limit) and:

1. tries every set of up to `maxStops` stores (at most about 10,000 sets for 40
   stores and 3 stops, a fraction of a second);
2. in each set, buys every item at the store that sells it cheapest, so an item
   one store doesn't carry moves to the next-best store in the set;
3. keeps the set that covers the most items, then has the lowest
   `price + mileCost × miles`. Miles are each store's distance from the user,
   added up; a store with no known distance counts as the farthest known one.

It also finds the best single store, and reports the savings against it when
both get the same items. The response's `summary` reads like "Get 9 items at
Stop & Shop ($42.17) and 2 items at Whole Foods ($11.48). Total: $53.65 plus
3.1 miles. Saves $8.20 compared with the best single store."

## Credits and caching

The free SerpApi plan has 250 searches a month. Responses are cached under
`data/cache/serpapi/` (gitignored): shopping results for 6 hours, store
locations and place names for 30 days. Delete that folder to force fresh data.

Quick command-line check of the search: `python -m store_adapters.retailer_apis.serpapi_testing`
