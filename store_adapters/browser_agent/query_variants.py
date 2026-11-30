"""Other ways a store might name a grocery item, so a search can still find it
when the store words it differently ("2% milk" vs "reduced fat milk").

The grocery dictionary (``store_adapters/matching/grocery_terms.py``) answers
first, without any API call. Claude is asked only for a search the dictionary
has no phrasings for, and its answer is saved in Checki's database for a year,
so each search is asked about once, whoever searches it next.

Checki writes the phrasings, not the browser agent, so every store is searched
with the same words.
"""

from __future__ import annotations

import anthropic
from pydantic import BaseModel, Field

import storage
from store_adapters.matching.grocery_terms import alternative_searches

CACHE_TTL_SECONDS = 365 * 24 * 60 * 60
# Claude is asked for this many once; callers take as many as they need.
CLAUDE_PHRASINGS = 5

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


def claude_phrasings(query: str, client: anthropic.Anthropic | None = None) -> list[str]:
    """Claude's other phrasings of a search, from the database when it was asked before."""
    phrasings, _ = storage.cached(
        "claude_phrasings",
        storage.digest(_normalize(query)),
        CACHE_TTL_SECONDS,
        lambda: _ask_claude(query, CLAUDE_PHRASINGS, client),
        service="claude",
    )
    return phrasings


def similar_queries(query: str, count: int = 3, client: anthropic.Anthropic | None = None) -> list[str]:
    """The search itself, then up to ``count`` other phrasings of the same item:
    the grocery dictionary's, or Claude's when the dictionary has none.

    Reads ANTHROPIC_API_KEY from the environment unless ``client`` is given.
    Raises QueryVariantError when Claude is needed but can't be reached or gives no answer.
    """
    query = " ".join(query.split())
    if count <= 0:
        return [query]

    variants = alternative_searches(query, count) or claude_phrasings(query, client)

    phrasings = [query]
    seen = {_normalize(query)}
    for variant in variants:
        variant = " ".join(str(variant).split())
        if variant and _normalize(variant) not in seen:
            seen.add(_normalize(variant))
            phrasings.append(variant)
    return phrasings[: count + 1]
