import { defineConfig } from "vite";

// Send /api calls to the FastAPI backend (see backend/app/main.py).
export default defineConfig({
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
  preview: {
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
