# Backend

Python FastAPI API. It also serves the pages in `frontend/pages`, so the frontend can call `/api/...` with `fetch`.

- `POST /api/stores` finds grocery stores near a point with Google Places (name, address, phone, hours). When the request includes `origin`, it adds travel times from Google's route matrix.

## Run it

In your Google Cloud project, enable **Places API (New)** and **Routes API**. Then add your key to a `.env` file in the repo root:

```
GOOGLE_PLACES_API_KEY=your-key
GOOGLE_DISTANCE_MATRIX_API_KEY=your-key
```

From the repo root:

```
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.app.main:app --reload --port 5173
```

Open http://localhost:5173/map.html
