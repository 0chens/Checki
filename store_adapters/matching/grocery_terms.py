"""Grocery wording without an API call: one spelling for sizes and synonyms, and
other ways to phrase a search.

* ``normalize_search`` gives a search one spelling before it goes to Google
  Shopping ("2 Percent Milk 1/2 Gal" -> "2% milk half gallon"), so searches that
  mean the same thing share one saved answer.
* ``canonical_text`` and ``stem`` let product matching (product_match.py) treat
  equal things as equal: sizes become one token ("Half Gal", "0.5 gal" and
  "64 fl oz" -> "64oz"; "dozen" and "12 ct" -> "12ct"), synonyms one phrase
  ("fat free milk" -> "skim milk") and plurals their singular ("eggs" -> "egg").
* ``alternative_searches`` rewrites a search with synonyms, other size spellings
  and the singular ("2% milk half gallon" -> "reduced fat milk half gallon",
  "2% milk 64 oz"; "bananas" -> "banana"). Checki tries these before asking
  Claude for phrasings (query_variants.py), and only asks Claude when this
  dictionary has nothing for a search.
"""

from __future__ import annotations

import re
from fractions import Fraction
from itertools import chain, zip_longest

# Interchangeable names for the same item. Matching rewrites every name in a group
# to the first one; alternative searches swap them. Keep each name specific enough
# that it can't be part of a different product ("seltzer" alone would also match
# "hard seltzer").
SYNONYMS: list[tuple[str, ...]] = [
    ("2% milk", "2% reduced fat milk", "reduced fat milk"),
    ("1% milk", "1% low fat milk", "1% lowfat milk", "low fat milk", "lowfat milk"),
    ("skim milk", "fat free milk", "nonfat milk", "non fat milk"),
    ("heavy cream", "heavy whipping cream"),
    ("green onions", "scallions"),
    ("chickpeas", "garbanzo beans"),
    ("green beans", "string beans"),
    ("russet potatoes", "baking potatoes"),
    ("ground beef", "hamburger meat"),
    ("hot dogs", "frankfurters"),
    ("canned tuna", "tuna fish"),
    ("powdered sugar", "confectioners sugar"),
    ("granulated sugar", "white sugar"),
    ("rolled oats", "old fashioned oats"),
    ("white bread", "white sandwich bread"),
    ("hamburger buns", "burger buns"),
    ("macaroni and cheese", "mac and cheese", "mac n cheese"),
    ("frozen french fries", "frozen fries"),
    ("ice pops", "freezer pops", "popsicles"),
    ("sparkling water", "seltzer water", "carbonated water"),
    ("bottled water", "spring water"),
    ("ketchup", "catsup"),
    ("coffee pods", "k cup pods", "k cups"),
    ("toilet paper", "bath tissue"),
    ("dish soap", "dishwashing liquid"),
    ("laundry detergent", "laundry soap"),
    ("dryer sheets", "fabric softener sheets"),
    ("aluminum foil", "tin foil"),
    ("plastic wrap", "cling wrap"),
    ("zip top bags", "resealable bags"),
    ("trash bags", "garbage bags"),
    ("disinfecting wipes", "disinfectant wipes"),
    ("cotton swabs", "q tips"),
    ("cat litter", "kitty litter"),
]

# --------------------------------------------------------------------------
# Spelling
# --------------------------------------------------------------------------

_HYPHEN_BETWEEN_WORDS = re.compile(r"(?<=[a-z])-(?=[a-z])")


def _clean(text: str) -> str:
    """Lowercase words, numbers, %, / and decimal points; everything else is a space."""
    text = text.lower().replace("&", " and ").replace("'", "").replace("’", "")
    text = _HYPHEN_BETWEEN_WORDS.sub(" ", text)  # fat-free -> fat free, k-cup -> k cup
    text = re.sub(r"(\d)\s*(?:%|percent\b)", r"\1%", text)  # "2 percent" -> "2%"
    text = re.sub(r"[^a-z0-9%./]+", " ", text)
    return " ".join(text.split())


# One spelling per unit for searches. Amounts are kept as written: "64 oz" stays "64 oz".
_SEARCH_SPELLINGS = [
    (re.compile(r"\b(?:1/2|0?\.5|half)[\s-]*gal(?:lon)?s?\b\.?"), "half gallon"),
    (re.compile(r"\b(\d+(?:\.\d+)?)[\s-]*gal(?:lon)?s?\b\.?"), r"\1 gallon"),
    (re.compile(r"\bgals?\b\.?"), "gallon"),
    (re.compile(r"\b(\d+(?:\.\d+)?)[\s-]*(?:lbs?|pounds?)\b\.?"), r"\1 lb"),
    (re.compile(r"\b(\d+(?:\.\d+)?)[\s-]*(?:fl\.?\s*oz|fluid\s+ounces?)\b\.?"), r"\1 fl oz"),
    (re.compile(r"\b(\d+(?:\.\d+)?)[\s-]*(?:oz|ounces?)\b\.?"), r"\1 oz"),
    (re.compile(r"\bdoz\b\.?"), "dozen"),
]


def normalize_search(query: str) -> str:
    """One spelling for a search: lowercase, single spaces, "2%" and one spelling per
    unit ("1/2 Gal" -> "half gallon", "2 lbs" -> "2 lb"). Brands and words stay."""
    text = _HYPHEN_BETWEEN_WORDS.sub(" ", query.lower().replace("&", " and "))
    text = re.sub(r"(\d)\s*(?:%|percent\b)", r"\1%", text)
    for pattern, spelling in _SEARCH_SPELLINGS:
        text = pattern.sub(spelling, text)
    return " ".join(text.split())


# --------------------------------------------------------------------------
# Sizes
# --------------------------------------------------------------------------

_AMOUNT = r"(?P<amount>\d+/\d+|\d*\.\d+|\d+|half)"
# (unit pattern, canonical unit, how many canonical units one of it is)
_UNITS = [
    (r"gal(?:lon)?s?", "oz", 128),
    (r"qt|quarts?", "oz", 32),
    (r"pt|pints?", "oz", 16),
    (r"fl\.?\s*oz|fluid\s+ounces?|oz|ounces?", "oz", 1),
    (r"lbs?|pounds?", "oz", 16),
    (r"ml|milliliters?|millilitres?", "ml", 1),
    (r"l|liters?|litres?", "ml", 1000),
    (r"ct|count|pk|pack|pcs?|pieces?", "ct", 1),
    (r"dozen|doz", "ct", 12),
]
_SIZE_WITH_AMOUNT = [
    (re.compile(rf"(?<![a-z0-9./]){_AMOUNT}\s*-?\s*(?:{pattern})\.?(?![a-z])"), unit, factor)
    for pattern, unit, factor in _UNITS
]
# "12 eggs" is a count too; the word stays so the title still says eggs.
_EGG_COUNT = re.compile(r"(?<![a-z0-9./])(\d+)\s+(eggs?)\b")
# Units that mean one of themselves when written alone: "gallon", "dozen".
_SIZE_ALONE = [
    (re.compile(r"(?<![a-z0-9])(?:gallon|gal)(?![a-z])"), (128, "oz")),
    (re.compile(r"(?<![a-z0-9])quart(?![a-z])"), (32, "oz")),
    (re.compile(r"(?<![a-z0-9])pint(?![a-z])"), (16, "oz")),
    (re.compile(r"(?<![a-z0-9])dozen(?![a-z])"), (12, "ct")),
]


def _amount(text: str) -> Fraction:
    return Fraction(1, 2) if text == "half" else Fraction(text)


def _size_token(value: Fraction, unit: str) -> str:
    number = float(value)
    return f"{number:g}{unit}" if number != int(number) else f"{int(number)}{unit}"


def _sizes(text: str) -> str:
    """Every size in cleaned text as one token: "half gallon" -> "64oz", "12 ct" -> "12ct"."""
    for pattern, unit, factor in _SIZE_WITH_AMOUNT:
        text = pattern.sub(lambda m, u=unit, f=factor: f" {_size_token(_amount(m['amount']) * f, u)} ", text)
    text = _EGG_COUNT.sub(r" \1ct \2 ", text)
    for pattern, (value, unit) in _SIZE_ALONE:
        text = pattern.sub(f" {value}{unit} ", text)
    return " ".join(text.split())


# --------------------------------------------------------------------------
# Synonyms and plurals
# --------------------------------------------------------------------------

def _phrase_pattern(phrase: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z0-9%]){re.escape(phrase)}(?![a-z0-9%])")


_GROUPS = [tuple(_clean(name) for name in group) for group in SYNONYMS]
# Longest first, so "2% reduced fat milk" is rewritten before "reduced fat milk".
_TO_CANONICAL = sorted(
    ((_phrase_pattern(name), group[0]) for group in _GROUPS for name in group[1:]),
    key=lambda pair: -len(pair[0].pattern),
)


def canonical_text(text: str) -> str:
    """Cleaned text with one token per size and the first name of every synonym group."""
    text = _sizes(_clean(text))
    for pattern, canonical in _TO_CANONICAL:
        text = pattern.sub(canonical, text)
    return text


def stem(word: str) -> str:
    """A rough singular shared by both forms: "berries" and "berry" -> "berri",
    "tomatoes" -> "tomato", "eggs" -> "egg". Words with digits are left alone."""
    if any(c.isdigit() for c in word) or len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        word = word[:-3] + "i"
    elif word.endswith("es") and word[:-2].endswith(("ch", "sh", "x", "ss", "o")):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    if word.endswith("y") and len(word) > 3:
        word = word[:-1] + "i"
    elif word.endswith("ie"):
        word = word[:-1]
    return word


def _singular(word: str) -> str | None:
    if len(word) <= 3 or not word.endswith("s") or word.endswith(("ss", "us", "is")):
        return None
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("es") and word[:-2].endswith(("ch", "sh", "x", "o")):
        return word[:-2]
    return word[:-1]


# --------------------------------------------------------------------------
# Alternative searches
# --------------------------------------------------------------------------

# Other ways to write a size, most common first.
_SIZE_SPELLINGS = {
    "64oz": ["half gallon", "64 oz", "1/2 gal"],
    "128oz": ["gallon", "128 oz", "1 gal"],
    "32oz": ["quart", "32 oz"],
    "16oz": ["16 oz", "1 lb"],
    "12ct": ["dozen", "12 ct", "12 count"],
    "6ct": ["half dozen", "6 ct"],
}
_UNIT_WORDS = {
    "gallon", "gal", "quart", "pint", "oz", "fl", "lb", "lbs", "ct", "count", "pack",
    "dozen", "half", "ml", "liter", "each", "ea",
}


def _size_swaps(text: str) -> list[str]:
    swaps = []
    patterns = [(p, u, f) for p, u, f in _SIZE_WITH_AMOUNT] + [(p, None, size) for p, size in _SIZE_ALONE]
    for pattern, unit, factor in patterns:
        for match in pattern.finditer(text):
            if unit is None:
                token = f"{factor[0]}{factor[1]}"
            else:
                token = _size_token(_amount(match["amount"]) * factor, unit)
            written = match.group(0).strip()
            if re.search(r"p(?:ac)?k", written):
                continue  # a 12 pack is not "a dozen"
            for spelling in _SIZE_SPELLINGS.get(token, []):
                if spelling != written:
                    swaps.append(f"{text[:match.start()]}{spelling}{text[match.end():]}")
        if swaps:
            return swaps  # one size per search is plenty
    return swaps


def _synonym_swaps(text: str) -> list[str]:
    swaps = []
    for group in _GROUPS:
        for name in sorted(group, key=len, reverse=True):
            match = _phrase_pattern(name).search(text)
            if match:
                swaps.extend(
                    f"{text[:match.start()]}{other}{text[match.end():]}" for other in group if other != name
                )
                break
    return swaps


def _singular_swap(text: str) -> str | None:
    """The search with its last item word in the singular ("bananas" -> "banana")."""
    words = text.split()
    for index in range(len(words) - 1, -1, -1):
        word = words[index]
        if not word.isalpha() or word in _UNIT_WORDS:
            continue
        singular = _singular(word)
        if singular is None:
            return None
        return " ".join([*words[:index], singular, *words[index + 1:]])
    return None


def alternative_searches(query: str, limit: int = 3) -> list[str]:
    """Up to ``limit`` other phrasings of a search from this dictionary, most useful first:
    synonyms and size spellings in turn, then the singular. [] when it knows none."""
    text = normalize_search(query)
    swaps = [s for s in chain.from_iterable(zip_longest(_synonym_swaps(text), _size_swaps(text))) if s]
    singular = _singular_swap(text)
    if singular:
        swaps.append(singular)

    phrasings, seen = [], {text}
    for swap in swaps:
        swap = " ".join(swap.split())
        if swap not in seen:
            seen.add(swap)
            phrasings.append(swap)
    return phrasings[:limit]
