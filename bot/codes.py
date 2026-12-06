"""Article / box normalisation. Pure functions, no database.

These are ARTICLE numbers: 8 digits, or only the last 5 (this store keeps 5-digit codes), not EAN barcodes.
Two garments that share a number are told apart by a name: 5 digits + "_" + a name (87305_брюки).
"""

import re
from typing import Literal

_SEPARATORS = re.compile(r"[\s\-_]")
_ARTICLE = re.compile(r"[0-9]{5}|[0-9]{8}")
_SHORT = re.compile(r"[0-9]{5}")
_NAMED = re.compile(r"([0-9]{5})_([^\W_]{1,12})")
_BOX = re.compile(r"[0-9A-ZА-ЯЁ\- ]{1,20}")
_LIST_SPLIT = re.compile(r"[\n,;]+")

QueryKind = Literal["short", "full"]


class InvalidQuery(ValueError):
    """Search text is neither five nor eight digits."""


def strip_separators(raw: str) -> str:
    return _SEPARATORS.sub("", raw)


def _named(raw: str) -> str | None:
    """'87305_Брюки' -> '87305_брюки'. The name needs a letter, so 12345_678 is not a name."""
    m = _NAMED.fullmatch(raw.strip().lower())
    return f"{m[1]}_{m[2]}" if m and not m[2].isdigit() else None


def classify_query(raw: str) -> tuple[QueryKind, str]:
    """Five digits -> every article with these digits; eight digits or a named article -> that one."""
    if named := _named(raw):
        return "full", named
    digits = strip_separators(raw)
    if _SHORT.fullmatch(digits):
        return "short", digits
    if _ARTICLE.fullmatch(digits):
        return "full", digits
    raise InvalidQuery(raw)


def normalize_article(raw: str) -> str | None:
    if named := _named(raw):
        return named
    digits = strip_separators(raw)
    return digits if _ARTICLE.fullmatch(digits) else None


def short_code(article_code: str) -> str:
    """The five digits people search by: the leading ones of a named article, else the last five."""
    return article_code[:5] if "_" in article_code else article_code[-5:]


def normalize_box(raw: str) -> str | None:
    """Place labels: 1-20 chars of digits, letters, space or dash, e.g. "РЯД 3 КОР 12".
    Case-insensitive, stored upper-case, repeated spaces collapsed."""
    label = " ".join(raw.upper().split())
    return label if _BOX.fullmatch(label) else None


def natural_key(label: str) -> tuple:
    """Sort labels naturally: 2 before 10, plain numbers before text, "РЯД 2 КОР 9" before "РЯД 2 КОР 10"."""
    if label.isascii() and label.isdigit():
        return (0, ((0, int(label), ""),))
    parts = re.split(r"(\d+)", label)
    return (1, tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts if p))


def parse_articles(text: str) -> tuple[list[str], list[str]]:
    """Split pasted text into (valid 5- or 8-digit articles without repeats, unreadable pieces).

    Pieces are separated by new lines, commas or semicolons; a piece that is not an article on its
    own is split on spaces once more (so "52660301 68823901" works, and so does "5266 0301").
    """
    valid: list[str] = []
    invalid: list[str] = []
    for piece in _LIST_SPLIT.split(text):
        piece = piece.strip()
        if not piece:
            continue
        code = normalize_article(piece)
        parts = [code] if code else [normalize_article(p) or p for p in piece.split()]
        for part in parts:
            if part is not None and normalize_article(part) == part:
                if part not in valid:
                    valid.append(part)
            else:
                invalid.append(part[:20])
    return valid, invalid
