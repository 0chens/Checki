"""Other ways a store might name a grocery item, so a store search can still find
it when the site words it differently ("2% milk" vs "reduced fat milk").

Checki writes the phrasings, not the browser agent, so every store is searched
with the same words. One Claude call per new search; answers are cached on disk
for 30 days under ``data/cache/query_variants``.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import anthropic
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = REPO_ROOT / "data" / "cache" / "query_variants"
CACHE_TTL_SECONDS = 30 * 24 * 60 * 60

MODEL = "claude-opus-5-5"

_SYSTEM_PROMPT = """You rewrite a shopper's grocery search the way US grocery store websites name the same item.

Rules:
- Keep the same product: the same kind of food, the same brand if one is given, and the same size or count if one is given. You may write a size another way ("half gallon", "1/2 gal", "64 oz").
- Never change the product, flavor, variety or fat content.
- Each phrasing is 2 to 6 words, written for a store's search box.
- Put the most likely phrasing first and do not repeat the original search."""


class _Phrasings(BaseModel):
    queries: list[str] = Field(description="Other search phrasings, most likely first")


class QueryVariantError(RuntimeError):
    """Claude could not write phrasings for this search."""


def _normalize(query: str) -> str:
    return " ".join(query.lower().split())


def _cache_path(query: str, count: int) -> Path:
    digest = hashlib.sha1(f"{count}:{query}".encode()).hexdigest()[:20]
    return CACHE_DIR / f"variants-{digest}.json"


def _read_cache(path: Path) -> list[str] | None:
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if time.time() - cached.get("fetched_at", 0) > CACHE_TTL_SECONDS:
        return None
    return cached.get("queries")


def _write_cache(path: Path, queries: list[str]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"fetched_at": time.time(), "queries": queries}), encoding="utf-8")
    except OSError:
        pass  # A cache miss next time is fine.


def _ask_claude(query: str, count: int, client: anthropic.Anthropic | None) -> list[str]:
    try:
        client = client or anthropic.Anthropic()
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            # Short, simple answer: low effort keeps it fast and cheap.
            output_config={"effort": "low"},
            # If the model declines, the API retries on a fallback model in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=_SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": f"Search: {query}\nWrite up to {count} other phrasings.",
            }],
            output_format=_Phrasings,
        )
    except anthropic.AnthropicError as error:  # network, rate limit, server errors
        raise QueryVariantError(f"Claude request failed: {error}") from None
    except TypeError as error:
        # The SDK raises TypeError when it finds no API key or login.
        if "authentication" not in str(error):
            raise
        raise QueryVariantError("no Anthropic credentials; set ANTHROPIC_API_KEY in .env") from None

    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise QueryVariantError(f"Claude gave no phrasings (stop reason: {response.stop_reason}).")
    return response.parsed_output.queries


def similar_queries(query: str, count: int = 3, client: anthropic.Anthropic | None = None) -> list[str]:
    """The search itself, then up to ``count`` other phrasings of the same item.

    Reads ANTHROPIC_API_KEY from the environment unless ``client`` is given.
    Raises QueryVariantError when Claude can't be reached or gives no answer.
    """
    query = " ".join(query.split())
    if count <= 0:
        return [query]

    path = _cache_path(_normalize(query), count)
    variants = _read_cache(path)
    if variants is None:
        variants = _ask_claude(query, count, client)
        _write_cache(path, variants)

    phrasings = [query]
    seen = {_normalize(query)}
    for variant in variants:
        variant = " ".join(str(variant).split())
        if variant and _normalize(variant) not in seen:
            seen.add(_normalize(variant))
            phrasings.append(variant)
    return phrasings[: count + 1]
