from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.app.api.stores import router as stores_router

load_dotenv()

app = FastAPI(title="Checki")
app.include_router(stores_router, prefix="/api")

# Serve the frontend pages from the same server, so the browser can call /api directly
PAGES = Path(__file__).resolve().parents[2] / "frontend" / "pages"
app.mount("/", StaticFiles(directory=PAGES, html=True), name="pages")
