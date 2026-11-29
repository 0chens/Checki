# Checki

Checki prices a whole grocery list at the physical stores near you, so you can
pick the cheapest or closest place to shop.

1. **Grocery list**: search live Google Shopping results (via SerpApi) and add
   products. Only stores you can walk into are shown; online-only sellers,
   delivery apps and marketplace sellers are left out.
2. **Compare stores**: every nearby store that carries your items, ranked by
   total price or distance, with budget and distance filters. A store can be
   checked on its own website (a Browser Use agent) for that branch's price and
   stock; the best stores are checked automatically and kept up to date.
3. **Store map**: the same stores on a map, with hours, phone numbers and
   travel times from Google. Stores with live website prices show in green.

## Repo layout

- `frontend/`: Vite + React + TypeScript app. See [frontend/README.md](frontend/README.md).
- `backend/`: FastAPI API the frontend calls at `/api`. See [backend/README.md](backend/README.md).
- `store_adapters/`: the SerpApi client (Google Shopping, Google Maps, locations),
  product-title matching, and the Browser Use agent that searches a store's own
  website (`browser_agent/`, see [backend/README.md](backend/README.md)).
- `integrations/`: Google Places (store branches, hours, phone), Google Routes
  (travel times) and the drive-time estimate.
- `data/cache/`: cached SerpApi responses, created on the first search (gitignored).

## Run it locally

Put your keys in a `.env` file in the repo root; [.env.example](.env.example)
lists them. You need a SerpApi key, plus a Google key for the store map.

Backend, from the repo root (one-time setup first):

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # macOS/Linux: .venv/bin/python
.venv/Scripts/python -m uvicorn backend.app.main:app --reload --port 8000
```

Frontend, in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173.
