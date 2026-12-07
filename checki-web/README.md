# checki-web

A standalone Next.js log in / sign up page for Checki (Supabase), with a
"Continue to Checki" button that opens the app in `frontend/`.

It is no longer used: `frontend/pages/login.tsx` now does the same inside the
app, and this folder isn't deployed (`vercel.json` leaves it out). Its home page
(`app/page.js`) is still the create-next-app starter page, and its "Open the
grocery map" link points at the Store map tab, which was removed (old `#/map`
links now open Compare stores).

## Run it

Put the Supabase keys in `checki-web/.env.local` (gitignored):

```
NEXT_PUBLIC_SUPABASE_URL=https://<project>.supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
# Optional: where "Continue to Checki" goes (default http://localhost:5173/)
NEXT_PUBLIC_CHECKI_APP_URL=
```

Then, from this folder:

```bash
npm install
npm run dev
```

and open http://localhost:3000/login.
