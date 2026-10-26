# Frontend

React and TypeScript frontend served with Vite.

From this folder, run `npm install` once, then `npm run dev`.
Open the localhost URL printed in the terminal. Keep the terminal running;
press Ctrl+C to stop the server.

`npm run build` checks TypeScript and generates the production site in `dist/`.
`npm run preview` serves that production build locally.

The entry point is `main.tsx`, which renders `pages/base.tsx` and imports
`styles/base.css`.
