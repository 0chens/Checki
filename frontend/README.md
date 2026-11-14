# Frontend

React and TypeScript frontend served with Vite.

From this folder, run `npm install` once, then `npm run dev`.
Open the localhost URL printed in the terminal. Keep the terminal running;
press Ctrl+C to stop the server.

The pages load live data from the backend, so start it too (see
`backend/README.md`). Vite proxies `/api` requests to `http://127.0.0.1:8000`.

`npm run build` checks TypeScript and generates the production site in `dist/`.
`npm run preview` serves that production build locally.

## Structure

- `main.tsx` renders `pages/base.tsx` and imports `styles/base.css`.
- `pages/base.tsx`: app shell (header, location picker, step tabs). It also
  holds the grocery list (saved in localStorage) and the current search.
  Routes are hash-based: `#/list`, `#/compare` and `#/map`.
- `pages/groceryList.tsx`: search products, tap to add/remove, set quantities
  and "any brand".
- `pages/compare.tsx`: ranks stores for the whole list by price or distance,
  with budget/distance filters.
- `pages/map.tsx`: nearby grocery stores on a MapLibre map (free OpenFreeMap
  tiles) with hours, phone numbers and travel times from Google. Uses the
  browser's location for travel times; "Search this area" reloads after the
  map is moved.
- `components/locationPicker.tsx`: city autocomplete.
- `components/searchBox.tsx`: grocery search bar with autocomplete. Suggestions
  come from `lib/groceryTerms.ts` (common grocery items, matched in the browser,
  so they use no SerpApi searches) plus recent searches saved in localStorage.
- `lib/api.ts`: typed API client. `lib/utils.ts`: formatting and small hooks.
