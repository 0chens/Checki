from typing import List

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException

from store_adapters.retailer_apis.kroger import KrogerClient, KrogerError, Product

load_dotenv()  # reads the untracked .env at the repo root (see .env.example)

app = FastAPI(title="Checki API")
kroger = KrogerClient()


@app.get("/products", response_model=List[Product])
def search_products(q: str, location_id: str):
    """e.g. /products?q=milk&location_id=<Kroger locationId>"""
    try:
        return kroger.search_products(q, location_id)
    except KrogerError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
