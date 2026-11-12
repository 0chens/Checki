"""Match the same grocery product across different store listings.

Store listings rarely share an exact title ("Horizon Organic Whole Milk, Half Gal"
vs "Horizon Organic Vitamin D Whole Milk 0.5 gal Carton"), so we compare word
sets. Unit-size normalization (64 fl oz == half gallon) is future work.
"""

from __future__ import annotations

import hashlib
import re

_FILLER_WORDS = {"a", "an", "and", "the", "of", "with", "for", "in", "by", "at", "per", "each", "ea"}
_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def title_tokens(title: str) -> list[str]:
    """Lowercase words of a title, minus filler words and stray single letters."""
    words = _TOKEN.findall(title.lower().replace("&", " and "))
    return [w for w in words if w not in _FILLER_WORDS and (len(w) > 1 or w.isdigit())]


def normalize_title(title: str) -> str:
    return " ".join(title_tokens(title))


def product_key(title: str) -> str:
    """Stable id for a product title; identical titles from different stores share it."""
    return hashlib.sha1(normalize_title(title).encode()).hexdigest()[:12]


def match_score(wanted_title: str, candidate_title: str) -> float:
    """0..1 similarity between two product titles (Dice coefficient on word sets)."""
    wanted = set(title_tokens(wanted_title))
    candidate = set(title_tokens(candidate_title))
    if not wanted or not candidate:
        return 0.0
    if wanted == candidate:
        return 1.0
    return 2 * len(wanted & candidate) / (len(wanted) + len(candidate))


def query_coverage(query: str, candidate_title: str) -> float:
    """Share of the search words that appear in a listing title ("any brand" matching)."""
    wanted = set(title_tokens(query))
    if not wanted:
        return 0.0
    return len(wanted & set(title_tokens(candidate_title))) / len(wanted)
