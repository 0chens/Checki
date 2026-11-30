# Frontend

React and TypeScript frontend served with Vite.

From this folder, run `npm install` once, then `npm run dev`.
Open the localhost URL printed in the terminal. Keep the terminal running;
press Ctrl+C to stop the server.

The pages load live data from the backend, so start it too (see
`backend/README.md`). Vite proxies `/api` requests to `http://127.0.0.1:8000`.

## Login and preferences

Log in and sign up use Supabase. Put the project's two keys in
`frontend/.env.local` (gitignored):

```
VITE_SUPABASE_URL=https://<project>.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
```

Without them the app opens with no login. After signing in, a user's
preferences (favorite stores, how far, price or distance first, budget) are
loaded from the Supabase `profiles` table, or asked for the first time.

`npm run build` checks TypeScript and generates the production site in `dist/`.
`npm run preview` serves that production build locally.

## Structure

- `main.tsx` renders `pages/base.tsx` inside `pages/login.tsx` and imports
  `styles/base.css`.
- `pages/login.tsx`: the Supabase log in / sign up screen. Once signed in it
  loads the user's preferences and shows the app, with "Preferences" and
  "Log out" buttons. `pages/preferences.tsx` is the preferences form.
- `lib/cloudState.ts`: for signed-in users, keeps the grocery list (Supabase
  `grocery_items`) and recent searches (`profiles.recent_searches`) in their
  account, with the browser copy as a cache. Logging out clears the browser
  copy, the trip checklist included.
- `lib/preferences.tsx`: loads and saves preferences and shares them with the
  pages. Compare stores starts from them (distance, sort order, budget); the
  compare page, trip plan and map mark favorite stores "Your store"; the trip
  plan starts on "Closest" for people who chose distance first, and can use
  only their stores.
- `pages/base.tsx`: app shell (header, location picker, step tabs). It also
  holds the grocery list (saved in localStorage), the current search, and the
  store comparison and its filters, which the compare page and the map share.
  Routes are hash-based: `#/list`, `#/compare`, `#/trip` and `#/map`.
- `pages/groceryList.tsx`: search products, tap to add/remove, set quantities
  and "any brand".
- `pages/compare.tsx`: ranks stores for the whole list by price or distance,
  with budget/distance filters, then lists the other grocery stores nearby that
  Google Shopping has no prices from. Each store can start a check of its own
  website (`lib/storeChecks.ts`) for the items not checked there in the last
  6 hours, which shows that branch's price and stock once it finishes.
- `pages/tripPlan.tsx`: the trip plan from `/api/trip-plan` for the compared
  stores within the distance limit: up to 1–3 stops, "Cheapest / Balanced /
  Closest" (how much each mile counts), and a shopping checklist saved in
  localStorage. Its map (`components/tripMap.tsx`, `lib/tripRoute.ts`) shows
  the round trip from your location (or the picked location) through the
  stops in Google's best order, by car or on foot, with each leg's time and an
  "Open in Google Maps" link for directions.
- `pages/map.tsx`: the stores the compare page shows (same filters, same
  order) on a MapLibre map (free OpenFreeMap tiles). Each store's branch,
  hours and phone number come from Google Places; travel times come from
  Google Routes, using the browser's location.
- `lib/comparison.ts`: fetches the comparison and applies the compare filters,
  for both pages.
- `components/locationPicker.tsx`: where to shop near: the browser's current
  location, a typed street address, or a city/ZIP code from the autocomplete.
- `components/locationNudge.tsx`: when the browser's position is over a mile
  from the header's location, offers "Use my current location" on Compare
  stores and the trip plan, so the nearest branches and real distances are used.
  Compare stores also links to the trip plan ("Build trip plan").
- `components/searchBox.tsx`: grocery search bar with autocomplete. Suggestions
  come from `lib/groceryTerms.ts` (common grocery items, matched in the browser,
  so they use no SerpApi searches) plus recent searches saved in localStorage.
- `lib/api.ts`: typed API client. `lib/utils.ts`: formatting and small hooks.
