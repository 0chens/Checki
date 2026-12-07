# Checki

Checki prices a whole grocery list at the physical stores near you, so you can
pick the cheapest or closest place to shop.

1. **Grocery list**: search live Google Shopping results (via SerpApi) and add
   products. Only stores you can walk into are shown; online-only sellers,
   delivery apps and marketplace sellers are left out.
2. **Compare stores**: every nearby store that carries your items, ranked by
   total price or distance, with budget and distance filters. Nearby grocery
   stores come from Google Places, so stores Google Shopping has no prices for
   are listed too. A store can be checked on its own website (a Browser Use
   agent) for that branch's price and stock.
3. **Trip plan**: splits the list across up to 3 stores for the lowest total,
   weighing the extra driving ("Get 4 items at Stop & Shop ($13.66) and 2 items
   at Whole Foods ($6.28). Total: $19.94 plus 3.1 miles. Saves $5.30 compared
   with the best single store."), with a checklist to tick off while shopping.

It runs as a website and, from the same code, as an iOS and Android app
(Capacitor, see [frontend/README.md](frontend/README.md)).

## Status: viable, not perfect

The whole flow works end to end (list, compare, trip plan with a route map,
login and preferences), but these are known gaps:

- Store website checks (Browser Use) need `BROWSER_USE_API_KEY` and have only
  been tried on a few store sites so far (see "Store website checks" in
  [backend/README.md](backend/README.md)).
- Prices come from Google Shopping, so stores that don't list there (Trader
  Joe's, Market Basket) only get prices from a website check.
- Stores, branches and distances are measured from the location in the
  header. When the browser is somewhere else, Compare stores and the trip plan
  offer "Use my current location"; until then the nearest branch can be missed.
- The trip plan weighs straight-line distance from where you start; the route
  map's times and miles come from Google Maps.
- Saving the list and preferences to Supabase hasn't been tested with a real
  account yet.
- The iOS and Android app isn't in the App Store or Google Play; it runs from
  Xcode or Android Studio.

## Repo layout

- `frontend/`: Vite + React + TypeScript app, also packaged as the iOS and
  Android app (`frontend/ios/`, `frontend/android/`). See [frontend/README.md](frontend/README.md).
- `backend/`: FastAPI API the frontend calls at `/api`. See [backend/README.md](backend/README.md).
- `store_adapters/`: the SerpApi client (Google Shopping, Google Maps, locations),
  product-title matching and the grocery dictionary (sizes, synonyms, other
  phrasings), and the Browser Use agent that searches a store's own website
  (`browser_agent/`, see [backend/README.md](backend/README.md)).
- `integrations/`: Google Places (nearby grocery stores, branches, hours, phone),
  Google Routes (the trip plan's route) and the straight-line distance and
  drive-time estimate (`distance_matrix/estimate.py`).
- `storage/`: the database every paid answer is saved in, with a time to live,
  so repeat searches reuse it: SQLite locally, Supabase Postgres when deployed.
- `api/index.py`, `vercel.json`, `requirements.txt`: the Vercel deployment (below).
- `data/cache/`: that database (`checki.db`) and test-run files, created on the
  first search (gitignored).
- `checki-web/`: an earlier standalone Next.js login page. The app in
  `frontend/` now has its own login, so it isn't used or deployed. See
  [checki-web/README.md](checki-web/README.md).

## Run it locally

Put your keys in a `.env` file in the repo root; [.env.example](.env.example)
lists them. You need a SerpApi key, plus a Google key (Places and Routes APIs)
for the nearby stores and the trip plan's route.

Backend, from the repo root (one-time setup first):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # macOS/Linux: .venv/bin/python
.venv/Scripts/python -m uvicorn backend.app.main:app --reload --reload-dir backend --reload-dir store_adapters --reload-dir integrations --reload-dir storage --port 8000
```

Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173.

## Deploy on Vercel (with Supabase)

One Vercel project serves both: the website (built from `frontend/`) and the API
as a Python function (`api/index.py`, which `vercel.json` sends every `/api/...`
request to). Vercel keeps no files between requests, so saved answers go to the
Supabase Postgres database instead of `checki.db`, in a `checki` schema that
Supabase's public Data API doesn't serve. The tables are created on the first
request.

Two things work differently there. Store website checks are off: they run for
minutes after their request returns, which Vercel's functions can't. And a saved
Google Shopping answer older than a day is fetched again before answering,
instead of shown at once and refreshed in the background.

1. **Supabase database address.** In the Supabase dashboard, open **Connect**,
   pick **Transaction pooler** and copy the URI (port 6543), with your database
   password filled in. Vercel can only reach the pooler, not the direct address.
2. **Copy the searches already saved** on your computer, so they aren't paid for
   again. Put the URI in `.env` as `DATABASE_URL=...`, run the command below, then
   remove the line again so local runs keep using `checki.db`:

   ```bash
   .venv/Scripts/python -m storage.copy_cache   # macOS/Linux: .venv/bin/python
   ```
3. **Vercel project.** Import the GitHub repo at vercel.com/new and keep the
   root directory as the repo root (`vercel.json` sets the build). Under
   Environment Variables add `DATABASE_URL`, `SERPAPI_API_KEY`,
   `GOOGLE_PLACES_API_KEY`, `GOOGLE_DISTANCE_MATRIX_API_KEY`, optionally
   `ANTHROPIC_API_KEY`, and the website's `VITE_SUPABASE_URL` and
   `VITE_SUPABASE_PUBLISHABLE_KEY` (from `frontend/.env.local`). Deploy.
4. **Same region.** Every search reads the database several times, so the API
   should run next to it. `vercel.json` pins the API to `iad1` (Washington,
   D.C.); if your Supabase project is elsewhere (Supabase: Project Settings >
   General), change `regions` in `vercel.json` to the nearest Vercel region.
5. **Logins.** In Supabase, Authentication > URL Configuration, set the Site URL
   to the Vercel address and add it under Redirect URLs, so sign-up emails link
   back to the deployed site.

The iOS and Android app can use this deployment as its backend: set
`VITE_MOBILE_API_URL` to the Vercel address (see [frontend/README.md](frontend/README.md)).
