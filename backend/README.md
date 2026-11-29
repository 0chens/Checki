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
| GET | `/api/health` | Are the keys configured (SerpApi, store website checks)? | free |
| GET | `/api/locations?q=` | Location autocomplete | free |
| GET | `/api/products/search?q=&location=&lat=&lng=` | Google Shopping results from nearby physical stores, grouped by product (same store rules as `/api/compare`) | 1 search unless cached; up to `SERPAPI_MAX_STORE_LOOKUPS` Google Maps lookups to confirm stores |
| POST | `/api/compare` | Price the whole list at every nearby physical store | reuses cached searches; up to `SERPAPI_MAX_STORE_LOOKUPS` Google Maps lookups to confirm stores |
| POST | `/api/stores/locate` | The compared stores' branches with phone and hours (Google Places Text Search), so the map shows the compare page's stores | none; one Google Places search per store |
| POST | `/api/travel` | Travel time and distance from `origin` to each store (Google Routes API) | none; uses Google Maps Platform usage |
| POST | `/api/store-checks` | Check one compared store's own website for the list, in the background (see below) | none; a Browser Use agent and cloud browser for a few minutes, Claude for similar phrasings, one Google Places search |
| GET | `/api/store-checks/{id}` | Is that check running, done or failed? | free |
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
5. If a store's own website was checked in the last 6 hours (see below), its
   results replace Google Shopping's for that store: each item's best in-stock
   match on the website (same matching rules) sets the price, and an item whose
   matches are all out of stock at that branch counts as missing. Items the
   website search didn't find keep their Google Shopping listing.
6. `app/services/inventory.py` `compare_stores` totals and ranks the stores.

## Credits and caching

The free SerpApi plan has 250 searches a month. Responses are cached under
`data/cache/serpapi/` (gitignored): shopping results for 6 hours, store
locations and place names for 30 days. Delete that folder to force fresh data.

Quick command-line check of the search: `python -m store_adapters.retailer_apis.serpapi_testing`

## Store website checks

A store check searches one compared store's own website with a
[Browser Use](https://browser-use.com) agent, to get that branch's price and
stock instead of Google Shopping's "Nearby" tag. The compare page shows a
"Check price and stock on the store's website" button on each store card when
`BROWSER_USE_API_KEY` and `GOOGLE_PLACES_API_KEY` are set (`ANTHROPIC_API_KEY`
is optional; without it, items are searched with the list's own words only).
Each check takes a few minutes and costs Browser Use credits, mostly for cloud
browser and proxy time, so automatic checks have a daily limit (see
"Automatic store updates" below).

`app/services/store_checks.py` runs a check in a background thread:

1. Google Places finds the store's branch near the user, with its website and
   address (`store_map.locate_branch`, the store map's lookup).
2. Claude writes up to 3 similar phrasings per item (`query_variants.py`). The
   site is searched for the picked product, or the search words for "any brand"
   items.
3. One agent sets the website to that branch and searches each item, the list's
   own words first (`store_search.py`).
4. The results are saved for 6 hours under `data/cache/store_checks/`, and
   `/api/compare` uses them for that store (step 5 of "How a comparison works").

Check status lives in memory, so restarting the server forgets running checks.

### Automatic store updates

`app/services/store_refresher.py` keeps stores' website data up to date without
anyone clicking:

- **Auto-check:** after each `/api/compare`, the best
  `STORE_CHECKS_AUTO_STORES` stores (default 2) with no recent check start a
  check in the background. Each store in the response carries `runningCheck`
  while a check of it runs, so the compare page and the store map show
  "Checking…" and refresh when it finishes.
- **Refresher:** a background thread (started with the API) wakes every
  `STORE_REFRESH_INTERVAL_MINUTES` (default 15) and re-checks watched stores
  whose data is older than `STORE_REFRESH_AFTER_HOURS` (default 5, before the
  6-hour expiry). A store is watched once it has been checked, automatically or
  by hand, and is forgotten when nobody has compared it for `STORE_WATCH_DAYS`
  (default 2).
- **Credit guard:** automatic checks stop at `STORE_CHECKS_DAILY_LIMIT` a day
  (default 20). Hand-started checks always run but count toward it. A store is
  not re-checked automatically within `STORE_REFRESH_AFTER_HOURS`, even if its
  check failed, so a broken store can't use up the day's checks.
- `STORE_REFRESH=off` turns automatic checks off; the button still works.
- `/api/health` reports `storeRefresh`: checks used today, the limit and how
  many stores are watched. State is saved in
  `data/cache/store_checks/refresher.json`.

Run one refresh pass by hand (or from cron) and wait for it to finish:

```
.venv/bin/python -m backend.app.services.store_refresher
```

The store map colours stores with live website data green, and each card says
which site its prices came from and when.

### Command-line test

`store_adapters/browser_agent/browser_use_testing.py` runs the same agent on any
store websites without the app. Add `BROWSER_USE_API_KEY` and
`ANTHROPIC_API_KEY` to `.env`, then from the repo root:

```bash
.venv/Scripts/python -m store_adapters.browser_agent.browser_use_testing --zip 12345 --site target.com --site stopandshop.com "2% milk half gallon" "large eggs dozen"
```

1. Claude writes up to 3 similar phrasings per item ("2% milk half gallon" ->
   "reduced fat milk half gallon", ...), cached 30 days under
   `data/cache/query_variants/` (`query_variants.py`).
2. One agent per store sets the site to the store nearest the ZIP code, then
   searches each item with the user's words first, trying the next phrasing
   only when the results don't show the item (`store_search.py`).
3. The script picks each item's match with the comparison's "any brand" rule:
   at least 60% of a phrasing's words in the title. "exact" means every word
   the user typed is in it.
4. It prints each store's results, steps, time and model cost, and saves the
   raw results under `data/cache/browser_use/`.

`--dry-run` prints the phrasings and the agent's instructions without opening a
browser; `--variants 0` searches with the user's words only; `--local` uses a
local Chromium window instead of a cloud browser. The model cost shown excludes
cloud browser and proxy time, which Browser Use bills separately.
