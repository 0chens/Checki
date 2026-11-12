# Backend

FastAPI app that serves live grocery data from SerpApi (Google Shopping) to the
frontend.

## Run it

From the repo root (one-time setup first):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # macOS/Linux: .venv/bin/python
```

Put your key in a `.env` file at the repo root (it is gitignored):

```
SERPAPI_API_KEY=your-key-here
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
| GET | `/api/products/search?q=&location=` | Google Shopping results grouped by product | 1 search unless cached |
| POST | `/api/compare` | Price the whole list at every store | reuses cached searches; up to `SERPAPI_MAX_STORE_LOOKUPS` Google Maps lookups for nearby stores without a distance |

## How a comparison works

1. Each list item remembers the search it came from. The comparison reuses that
   cached search, so pricing the list usually costs nothing.
2. For each store, the listing whose title best matches the picked product is
   chosen (`store_adapters/matching/product_match.py`). Items marked "any brand"
   take the store's cheapest listing that matches the search words instead.
   Listings over 3x the picked price (cases, multipacks) are ignored.
3. Distance comes from Google's "Nearby, 2 mi" tags on listings, or a Google Maps
   lookup for nearby stores without one (`integrations/distance_matrix/estimate.py`
   turns it into a drive-time estimate).
4. `app/services/inventory.py` `compare_stores` totals and ranks the stores.

## Credits and caching

The free SerpApi plan has 250 searches a month. Responses are cached under
`data/cache/serpapi/` (gitignored): shopping results for 6 hours, store
locations and place names for 30 days. Delete that folder to force fresh data.

Quick command-line check of the search: `python -m store_adapters.retailer_apis.serpapi_testing`
