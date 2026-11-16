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
| POST | `/api/stores/locate` | The compared stores' branches with phone and hours (Google Places Text Search), so the map shows the compare page's stores | none; one Google Places search per store |
| POST | `/api/travel` | Travel time and distance from `origin` to each store (Google Routes API) | none; uses Google Maps Platform usage |
| POST | `/api/stores` | Any grocery stores near a point with phone and hours (Google Places), plus travel times. Not used by the app now that the map follows the comparison | none; uses Google Maps Platform usage |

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

## Credits and caching

The free SerpApi plan has 250 searches a month. Responses are cached under
`data/cache/serpapi/` (gitignored): shopping results for 6 hours, store
locations and place names for 30 days. Delete that folder to force fresh data.

Quick command-line check of the search: `python -m store_adapters.retailer_apis.serpapi_testing`
