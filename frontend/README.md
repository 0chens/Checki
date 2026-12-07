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

The Supabase project needs two tables. The SQL that creates them isn't in the
repo; these are the columns the app reads and writes:

- `profiles`, one row per user: `id` (the user's id), `preferred_stores`,
  `max_distance_miles`, `priority` (`price` or `distance`), `max_budget`,
  `recent_searches`, `updated_at` (`lib/preferences.tsx`, `lib/cloudState.ts`).
- `grocery_items`, one row per list item: `user_id`, `product_id`, `title`,
  `query`, `thumbnail`, `price`, `quantity`, `any_brand`, plus `added_at` and
  `id` filled in by the database (the list is shown in that order); unique on
  (`user_id`, `product_id`) (`lib/cloudState.ts`).

Row-level security on both should let users read and change only their own rows.

`npm run build` checks TypeScript and generates the production site in `dist/`.
`npm run preview` serves that production build locally.

## iOS and Android app

The same React app also ships as a native iOS and Android app, built with
[Capacitor](https://capacitorjs.com). `ios/` and `android/` are the native
projects; `capacitor.config.json` holds the app's name and id (`com.checki.app`).
On phones (and narrow browser windows) the steps become a bottom tab bar, and
the app asks for location through the phone's own permission prompt.

The app has no Vite proxy, so it calls the backend directly. Set where it is in
`frontend/.env.local`:

```
VITE_MOBILE_API_URL=http://localhost:8000
```

`localhost` works in the iOS Simulator (it shares the Mac's network). On a real
phone, or the Android emulator, use an address the phone can reach: the Mac's
Wi-Fi IP (for example `http://192.168.1.20:8000`, and start the backend with
`--host 0.0.0.0`) or a deployed backend. The backend allows the app's origins
(`capacitor://localhost` on iOS, `https://localhost` on Android) by default;
add them to `CORS_ORIGINS` if you override it.

- `npm run ios` builds the site, copies it into the iOS project and opens
  Xcode. Pick a simulator or your phone and press Run. Running on a real
  iPhone needs a free Apple ID set as the signing team (Signing & Capabilities).
- `npm run android` does the same and opens Android Studio (install it first).
- `npm run mobile:build` only builds and copies, after any web change.
- `npm run mobile:icons` regenerates the app icons and splash screens from
  `resources/logo.png` (drawn from `resources/icon.svg`).

Publishing to the App Store or Google Play needs a paid developer account
($99/year for Apple, $25 once for Google) and a deployed backend.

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
  compare page and trip plan mark favorite stores "Your store"; the trip
  plan starts on "Closest" for people who chose distance first, and can use
  only their stores.
- `lib/supabase.ts`: the Supabase client (none without the two keys), and the
  session saved on this device, so a returning user sees the app at once.
- `pages/base.tsx`: app shell (header, location picker, step tabs). It also
  holds the grocery list (saved in localStorage, and in the user's account
  when signed in), the current search, and the
  store comparison and its filters, which the compare page and the trip plan share.
  Routes are hash-based: `#/list`, `#/compare` and `#/trip`.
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
- `lib/native.ts`: what differs in the iOS/Android app: the backend URL and
  asking for the user's location.
