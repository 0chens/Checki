# Backend

FastAPI app that serves live grocery data from SerpApi (Google Shopping), the
nearby grocery stores from Google Places and the trip plan's route from Google
Routes to the frontend.

## Run it

From the repo root (one-time setup first):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # macOS/Linux: .venv/bin/python
```

Put your keys in a `.env` file at the repo root (it is gitignored):

```
SERPAPI_API_KEY=your-key-here
# Nearby grocery stores and the trip plan's route: one Google key with Places API (New) and Routes API enabled
GOOGLE_PLACES_API_KEY=your-google-key
GOOGLE_DISTANCE_MATRIX_API_KEY=your-google-key
```

Then start the API on port 8000:

```bash
.venv/Scripts/python -m uvicorn backend.app.main:app --reload --reload-dir backend --reload-dir store_adapters --reload-dir integrations --reload-dir storage --timeout-graceful-shutdown 2 --port 8000
```

The frontend dev server proxies `/api` to it (see `frontend/vite.config.mts`).
Interactive docs: http://127.0.0.1:8000/docs

## Endpoints

| Method | Path | What it does | Cost |
| --- | --- | --- | --- |
| GET | `/api/health` | Are the keys configured (SerpApi, Google Places, store website checks)? | free |
| GET | `/api/usage?days=30` | Requests to each paid service: how many went out live and how many the database answered | free |
| GET | `/api/locations?q=` | Location autocomplete (cities, ZIP codes) | free |
| GET | `/api/locations/address?q=` | A typed street address: its exact point, shopping from its ZIP code | one Google Places search, not saved |
| GET | `/api/locations/here?lat=&lng=` | The browser's current position: that point, shopping from its ZIP code (Geocoding API if enabled on the key, else the nearest grocery store's ZIP) | Google Places / Geocoding, not saved |
| GET | `/api/products/search?q=&location=&lat=&lng=` | Google Shopping results from nearby physical stores, grouped by product (same store rules as `/api/compare`) | 1 SerpApi search unless saved, plus up to `SERPAPI_MAX_EXTRA_SEARCHES` follow-ups when few nearby stores have it; Google Places for the nearby stores (saved for a day) |
| POST | `/api/trip-route` | The round trip from `origin` through every stop and back, with Google picking the stops' order: route line, total and per-leg time and distance (Google Routes `computeRoutes`) | one Routes API request (waypoint optimization bills as Compute Routes Pro) |
| POST | `/api/trip-plan` | Split the list across up to `maxStops` (1–3) of the compared stores for the lowest total, counting each mile as `mileCost` dollars (see "Trip plan" below) | none; uses only the stores sent |
| POST | `/api/compare` | Price the whole list at every nearby physical store, plus the nearby grocery stores Google Shopping has no prices from | reuses the searches' saved answers; Google Places as above |
| POST | `/api/stores/locate` | The branches (with phone and hours) of trip plan stops the comparison found no position for, so the trip map can show them (Google Places Text Search) | one live Google Places search per store, not saved |
| POST | `/api/store-checks` | Check one store's own website for the list, in the background (see below) | a Browser Use agent and cloud browser for a few minutes, only for items not checked there in the last 6 hours |
| GET | `/api/store-checks/{id}` | Is that check running, done or failed? | free |

## Where the stores come from

Store discovery and prices are separate (`app/services/store_roster.py`):

- **Nearby grocery stores** come from Google Places by location: the 20 nearest
  grocery stores within 8 km and the 20 most popular within 16 km, one entry per
  chain with its nearest branch (`integrations/google_places`). This finds
  stores Google Shopping never lists, because they send Google no prices
  (Market Basket, Trader Joe's, Wegmans, Star Market, Roche Bros...).
- **Prices** come from Google Shopping. A seller counts as a store when it
  passes the physical-store rules below; the roster confirms it for free.

Roster stores without Google Shopping prices are listed under "Other grocery
stores near you" on the compare page, where their own website can be checked.

The location can be a city, a ZIP code, a street address or the browser's
current position (`app/services/user_location.py`). Stores and distances are
measured from its exact point; Google Shopping searches from its ZIP code, the
finest location Shopping offers. A store's distance is to the branch shown on
its card, not Google Shopping's "Nearby, 2 mi".

## How a search works

`app/services/catalog.py`:

1. The search gets one spelling first (`store_adapters/matching/grocery_terms.py`):
   "2 Percent Milk 1/2 Gal" is sent as "2% milk half gallon", so searches that
   mean the same thing share one saved answer.
2. Google Shopping is searched (1 credit unless saved in the last 24 hours).
3. If fewer than 3 nearby stores have listings, follow-up searches run, each only
   while that's still true, at most `SERPAPI_MAX_EXTRA_SEARCHES` (default 2):
   - the same search with Google's "Nearby" filter, which returns only listings
     in stock at stores near the location (for "milk" in Boston it found Stop &
     Shop, Walmart, 7-Eleven and ShopRite instead of only Stop & Shop);
   - another phrasing: the grocery dictionary's ("bananas" -> "banana", "2% milk"
     -> "reduced fat milk", "half gallon" -> "64 oz"), or Claude's when the
     dictionary has none (`query_variants.py`, saved for a year).
4. Listings from stores that aren't physical stores are dropped (below), and the
   rest are grouped by product.

## How a comparison works

1. Each list item remembers the search it came from. The comparison gathers it
   the same way, from the same saved answers, so pricing the list usually costs
   nothing.
2. For each store, the listing whose title best matches the picked product is
   chosen (`store_adapters/matching/product_match.py`). Items marked "any brand"
   take the store's cheapest listing that matches the search words instead.
   Titles are compared after the grocery dictionary gives sizes, synonyms and
   plurals one spelling ("Half Gal" = "64 fl oz", "fat free" = "skim", "eggs" =
   "egg"); a listing in a different size ("18 ct" for a dozen) doesn't match.
   Listings over 3x the picked price (cases, multipacks) are ignored.
3. Only brick-and-mortar stores are compared: grocery, convenience, pharmacy
   and big-box stores (`app/services/physical_stores.py`). A seller counts when
   Google tags its listings with local inventory ("Nearby, 2 mi"), or it's a
   chain in the nearby roster (Whole Foods and Target often list prices with no
   local inventory tag), and it isn't a delivery app (Instacart, DoorDash,
   Gopuff...) or marketplace seller ("Walmart - Some Seller"). Sellers tagged only "Also nearby" (no distance) or
   named like a website must also have a branch near the user: in the nearby
   roster (free), else a Google Places lookup by name within 15 miles. Without a
   Google Places key, a SerpApi Google Maps lookup is used instead (1 credit
   each, at most `SERPAPI_MAX_STORE_LOOKUPS`).
4. Distance comes from the "Nearby, 2 mi" tag or the branch found
   (`integrations/distance_matrix/estimate.py` turns it into a drive-time estimate).
5. If a store's branch was checked on its own website in the last 6 hours (see
   below), those results replace Google Shopping's for that store: each item's
   best in-stock match on the website (same matching rules) sets the price, and
   an item whose matches are all out of stock at that branch counts as missing.
   Items the website search didn't find keep their Google Shopping listing. A
   roster store with no Google Shopping prices joins the ranking this way.
6. `app/services/inventory.py` `compare_stores` totals and ranks the stores.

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

Everything Checki fetches from a paid service is saved in a SQLite database,
`data/cache/checki.db` (gitignored, `storage/__init__.py`), with the time it was
fetched. When `DATABASE_URL` is set (as on Vercel) it goes to Postgres instead
(see the root README). A repeat request inside that answer's time to live reuses it:

| Saved answer | Time to live |
| --- | --- |
| Google Shopping search (SerpApi) | 24 hours (`SERPAPI_SHOPPING_FRESH_HOURS`); up to 48 hours old is shown at once and refreshed in the background (`SERPAPI_SHOPPING_STALE_HOURS`) |
| SerpApi Google Maps lookup, locations | 30 days |
| Google Places nearby stores and branch lookups | `PLACES_CACHE_HOURS` (24) |
| Store website check, per branch (Google Places ID) and item | 6 hours |
| Claude's phrasings of a search | 1 year |

Nearby users share answers: locations are rounded to about 1 km, and a store
check is saved per branch, so milk checked at one Target is reused by anyone
whose comparison includes that Target, whatever else is on their list. Google's
terms let apps keep place IDs indefinitely but limit caching other Places
content, so keep `PLACES_CACHE_HOURS` short. `/api/stores/locate` asks Google
Places live, without saving.

`GET /api/usage` shows how many requests each service answered live and how many
came from the database. The free SerpApi plan has 250 searches a month. Delete
`data/cache/checki.db` to force fresh data. Any JSON files left under
`data/cache/serpapi/` are from before the database existed and are no longer read.

Quick command-line check of the search: `python -m store_adapters.retailer_apis.serpapi_testing`

## Store website checks

A store check searches one store's own website with a
[Browser Use](https://browser-use.com) agent, to get that branch's price and
stock instead of Google Shopping's "Nearby" tag. The compare page shows a check
button on each store card, and on each nearby store without prices, when
`BROWSER_USE_API_KEY` and `GOOGLE_PLACES_API_KEY` are set (`ANTHROPIC_API_KEY`
is optional). Each check takes a few minutes and costs Browser Use credits, so
checks only run when someone clicks, and only for what isn't saved yet.

What a check costs (measured on target.com, Browser Use's prices): the agent's
model is tiny with `bu-fast` ($0.001 for 5 steps; `bu-4.0` was $0.11 for 18),
the cloud browser is $0.02-0.06 an hour, and the residential proxy is $5 per GB
of pages loaded, which was most of a $1 check. A direct connection is $0.20 per
GB. So checks default to `bu-fast` and no proxy, and use the proxy only for a
site that blocks the browser without it (`STORE_CHECKS_PROXY=auto`: one retry
with the proxy, then that site always gets it). A check that stops early (step
limit, out of credits) keeps the items it had already found. A local browser
(`STORE_CHECKS_BROWSER=local`) is free but was blocked by Target, Stop & Shop
and Whole Foods. All four settings are in `.env.example`.

`app/services/store_checks.py`:

1. The store's branch near the user, with its website and address: its roster
   entry, else a Google Places lookup (`store_roster.find_branch`).
2. Items that branch was checked for in the last 6 hours are reused. If that's
   the whole list, the check is done at once and no browser opens; otherwise
   only the remaining items are searched: in a background thread here, or, on
   serverless hosts like Vercel (`STORE_CHECKS_RUNNER=hosted`), as a run on
   Browser Use's own servers (`store_adapters/browser_agent/cloud_runs.py`)
   whose id and status are saved in the database, so any server can answer the
   page's status polls. A hosted run stops at `STORE_CHECKS_MAX_COST_USD` ($1)
   or after 15 minutes.
3. Phrasings per item: up to 3 from the grocery dictionary, or Claude's when the
   dictionary has none (`query_variants.py`). The site is searched for the
   picked product, or the search words for "any brand" items.
4. One agent sets the website to that branch and searches each item, the list's
   own words first (`store_search.py`).
5. The results are saved per branch and item for 6 hours, and `/api/compare`
   uses them for that store (step 5 of "How a comparison works").

Check status lives in memory, so restarting the server forgets running checks.

### Command-line test

`store_adapters/browser_agent/browser_use_testing.py` runs the same agent on any
store websites without the app. Add `BROWSER_USE_API_KEY` (and optionally
`ANTHROPIC_API_KEY`) to `.env`, then from the repo root:

```bash
.venv/Scripts/python -m store_adapters.browser_agent.browser_use_testing --zip 12345 --site target.com --site stopandshop.com "2% milk half gallon" "large eggs dozen"
```

1. Each item gets up to 3 similar phrasings ("2% milk half gallon" -> "2% reduced
   fat milk half gallon", "2% milk 64 oz", ...): the grocery dictionary's, or
   Claude's when it has none, saved in the database (`query_variants.py`).
2. One agent per store sets the site to the store nearest the ZIP code, then
   searches each item with the user's words first, trying the next phrasing
   only when the results don't show the item (`store_search.py`).
3. The script picks each item's match with the comparison's "any brand" rule:
   at least 60% of a phrasing's words in the title. "exact" means every word
   the user typed is in it.
4. It prints each store's results, steps, time and model cost, and saves the
   raw results under `data/cache/browser_use/`.

`--dry-run` prints the phrasings and the agent's instructions without opening a
browser; `--variants 0` searches with the user's words only; `--local` and
`--cloud` override `STORE_CHECKS_BROWSER`. The model cost shown excludes cloud
browser and proxy time, which Browser Use bills separately (see the dashboard's
Usage page).
