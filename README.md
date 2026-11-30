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
4. **Store map**: the same stores on a map, with hours, phone numbers and
   travel times from Google.

## Repo layout

- `frontend/`: Vite + React + TypeScript app. See [frontend/README.md](frontend/README.md).
- `backend/`: FastAPI API the frontend calls at `/api`. See [backend/README.md](backend/README.md).
- `store_adapters/`: the SerpApi client (Google Shopping, Google Maps, locations),
  product-title matching and the grocery dictionary (sizes, synonyms, other
  phrasings), and the Browser Use agent that searches a store's own website
  (`browser_agent/`, see [backend/README.md](backend/README.md)).
- `integrations/`: Google Places (nearby grocery stores, branches, hours, phone),
  Google Routes (travel times) and the drive-time estimate.
- `storage/`: the SQLite database every paid answer is saved in, with a time to
  live, so repeat searches reuse it.
- `data/cache/`: that database (`checki.db`) and test-run files, created on the
  first search (gitignored).

## Run it locally

Put your keys in a `.env` file in the repo root; [.env.example](.env.example)
lists them. You need a SerpApi key, plus a Google key for the nearby stores and
the store map.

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
