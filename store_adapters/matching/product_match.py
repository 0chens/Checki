"""Match the same grocery product across different store listings.

Store listings rarely share an exact title ("Horizon Organic Whole Milk, Half Gal"
vs "Horizon Organic Vitamin D Whole Milk 0.5 gal Carton"), so we compare word
sets. Before comparing, the grocery dictionary (grocery_terms.py) gives sizes,
synonyms and plurals one spelling: both titles above say "64oz", "fat free milk"
counts as "skim milk", and "eggs" as "egg".
"""

from __future__ import annotations

import hashlib
import re

from store_adapters.matching.grocery_terms import canonical_text, stem

_FILLER_WORDS = {"a", "an", "and", "the", "of", "with", "for", "in", "by", "at", "per", "each", "ea"}
_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_SIZE_TOKEN = re.compile(r"^(\d+(?:\.\d+)?)(oz|ml|ct)$")  # from grocery_terms: "64oz", "12ct"
# Sizes this close count as the same ("64 oz" vs "63.9 oz").
_SIZE_TOLERANCE = 0.05


def title_tokens(title: str) -> list[str]:
    """Lowercase words of a title, minus filler words and stray single letters."""
    words = _TOKEN.findall(title.lower().replace("&", " and "))
    return [w for w in words if w not in _FILLER_WORDS and (len(w) > 1 or w.isdigit())]


def match_tokens(title: str) -> set[str]:
    """The words product matching compares: ``title_tokens`` after the grocery
    dictionary's sizes, synonyms and singulars."""
    words = _TOKEN.findall(canonical_text(title))
    return {stem(w) for w in words if w not in _FILLER_WORDS and (len(w) > 1 or w.isdigit())}


def normalize_title(title: str) -> str:
    return " ".join(title_tokens(title))


def product_key(title: str) -> str:
    """Stable id for a product title; identical titles from different stores share it.

    Built from the plain words, not ``match_tokens``, so ids saved in people's
    lists don't change when the grocery dictionary does.
    """
    return hashlib.sha1(normalize_title(title).encode()).hexdigest()[:12]


def _sizes(tokens: set[str]) -> dict[str, list[float]]:
    sizes: dict[str, list[float]] = {}
    for token in tokens:
        match = _SIZE_TOKEN.match(token)
        if match:
            sizes.setdefault(match.group(2), []).append(float(match.group(1)))
    return sizes


def sizes_conflict(wanted: set[str], candidate: set[str]) -> bool:
    """Do both say a size in the same unit, and no two of them agree? A half gallon
    is not the same product as a gallon, nor a dozen eggs as 18. A title without
    a size, or with one in another unit (ml vs oz), doesn't conflict."""
    candidate_sizes = _sizes(candidate)
    for unit, values in _sizes(wanted).items():
        others = candidate_sizes.get(unit)
        if others and not any(abs(a - b) <= _SIZE_TOLERANCE * max(a, b) for a in values for b in others):
            return True
    return False


def match_score(wanted_title: str, candidate_title: str) -> float:
    """0..1 similarity between two product titles (Dice coefficient on word sets);
    0 when they name different sizes."""
    wanted = match_tokens(wanted_title)
    candidate = match_tokens(candidate_title)
    if not wanted or not candidate or sizes_conflict(wanted, candidate):
        return 0.0
    if wanted == candidate:
        return 1.0
    return 2 * len(wanted & candidate) / (len(wanted) + len(candidate))


def query_coverage(query: str, candidate_title: str) -> float:
    """Share of the search words that appear in a listing title ("any brand" matching);
    0 when the listing is a different size than the search asks for."""
    wanted = match_tokens(query)
    candidate = match_tokens(candidate_title)
    if not wanted or sizes_conflict(wanted, candidate):
        return 0.0
    return len(wanted & candidate) / len(wanted)
