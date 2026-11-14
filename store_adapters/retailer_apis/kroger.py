"""Kroger Public API: price and stock for one Kroger store.

Credentials come from KROGER_CLIENT_ID / KROGER_CLIENT_SECRET (see .env.example).
Kroger's `locationId` is not a Google Places id; get it from Kroger's /locations API.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional

import httpx

BASE_URL = "https://api.kroger.com/v1"

_STOCK_LEVELS = {
    "HIGH": "in_stock",
    "LOW": "low_stock",
    "TEMPORARILY_OUT_OF_STOCK": "out_of_stock",
}


@dataclass
class Product:
    name: str
    store: str
    price: Optional[float]  # current shelf price (promo price if there is one)
    availability: str  # in_stock | low_stock | out_of_stock | unknown
    last_updated: str  # ISO 8601 UTC time this data was fetched


class KrogerError(Exception):
    """Missing credentials, or Kroger returned an error / could not be reached."""


class KrogerClient:
    def __init__(self, client_id=None, client_secret=None, http=None) -> None:
        self._client_id = client_id or os.getenv("KROGER_CLIENT_ID")
        self._client_secret = client_secret or os.getenv("KROGER_CLIENT_SECRET")
        self._http = http or httpx.Client(base_url=BASE_URL, timeout=10.0)
        self._token: Optional[str] = None
        self._token_expires_at = 0.0

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires_at:
            return self._token
        if not self._client_id or not self._client_secret:
            raise KrogerError(
                "Set KROGER_CLIENT_ID and KROGER_CLIENT_SECRET (see .env.example)."
            )
        try:
            resp = self._http.post(
                "/connect/oauth2/token",
                auth=(self._client_id, self._client_secret),
                data={"grant_type": "client_credentials", "scope": "product.compact"},
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise KrogerError(f"Kroger token request failed: {exc}") from exc
        body = resp.json()
        self._token = body["access_token"]
        # Refresh a minute early so a token never expires mid-request.
        self._token_expires_at = time.time() + int(body.get("expires_in", 1800)) - 60
        return self._token

    def search_products(self, query: str, location_id: str) -> List[Product]:
        """Search one Kroger store for `query`. Price and stock need a location id."""
        try:
            resp = self._http.get(
                "/products",
                params={
                    "filter.term": query,
                    "filter.locationId": location_id,
                    "filter.limit": 10,
                },
                headers={"Authorization": f"Bearer {self._get_token()}"},
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise KrogerError(f"Kroger product search failed: {exc}") from exc

        fetched_at = datetime.now(timezone.utc).isoformat()
        products = []
        for raw in resp.json().get("data", []):
            sku = (raw.get("items") or [{}])[0]
            price = sku.get("price") or {}
            promo = price.get("promo") or None  # Kroger sends 0 when there is no promo
            stock = (sku.get("inventory") or {}).get("stockLevel")
            products.append(
                Product(
                    name=raw.get("description", ""),
                    store="Kroger",
                    price=promo if promo is not None else price.get("regular"),
                    availability=_STOCK_LEVELS.get(stock, "unknown"),
                    last_updated=fetched_at,
                )
            )
        return products
