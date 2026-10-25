# StoreChecker starter scaffold

Folder structure only, based on StoreChecker Initial Thoughts.docx and StoreChecker_Project.pdf. This scaffold contains brief README placeholders, a .gitignore, an .env.example with blank values, and empty Python package markers. It is not a runnable application: there are no features, dependencies, routes, schemas, migrations, adapters, algorithms, jobs, or test implementations.

The web app starts with a static prototype; Next.js is a possible later transition. The backend is planned for FastAPI, with Supabase/Postgres storage and a separate Python worker using Redis and either RQ or Celery. Store adapters feed the price_fetch queue; later voice integration uses the calls queue. The trip optimizer and external integrations have separate folders.

## Folder overview

- `frontend/`: Web frontend: HTML/CSS/JavaScript prototype first; consider Next.js when shared state warrants it.
- `backend/`: Python FastAPI API placeholder. No application entry point or routes are implemented.
- `worker/`: Background Python worker placeholder. RQ or Celery with Redis remains a future choice.
- `database/`: Supabase/Postgres persistence placeholder for shared prices, stock, timestamps, accounts, and lists.
- `store_adapters/`: Placeholder for modular retailer API and permitted website adapters.
- `trip_optimizer/`: Placeholder for assigning list items to stores while considering prices, travel, stop limits, and unavailable items.
- `integrations/`: External-service placeholders. Provider choices remain open where the proposal offers alternatives.
- `tests/`: Test folders only; no test cases or test configuration are implemented.
- `docs/`: Documentation placeholders based on StoreChecker Initial Thoughts.docx and StoreChecker_Project.pdf.
- `config/`: Placeholder for future environment, deployment, cache-expiry, queue, and provider configuration. No runnable configuration included.
- `data/`: Static and mock data placeholders only; no records included.

## Future decisions

Queue library, maps and voice providers, cache lifetime, item matching details, and frontend migration timing remain undecided. Calling and device apps are later-phase ideas. Shared results should eventually retain source and age; data freshness and collection limits belong in future design work. No credentials or proposal attachments are bundled.
