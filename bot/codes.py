"""Article / box normalisation. Pure functions, no database.

These are ARTICLE numbers: 8 digits, or only the last 5 (this store keeps 5-digit codes), not EAN barcodes.
"""

import re
from typing import Literal

_SEPARATORS = re.compile(r"[\s\-_]")
_ARTICLE = re.compile(r"[0-9]{5}|[0-9]{8}")
_SHORT = re.compile(r"[0-9]{5}")
_BOX = re.compile(r"[0-9A-ZА-ЯЁ\- ]{1,20}")
_LIST_SPLIT = re.compile(r"[\n,;]+")

QueryKind = Literal["short", "full"]


class InvalidQuery(ValueError):
    """Search text is neither five nor eight digits."""


def strip_separators(raw: str) -> str:
    return _SEPARATORS.sub("", raw)


def classify_query(raw: str) -> tuple[QueryKind, str]:
    """Five digits -> last five digits of an article; eight digits -> the full article."""
    digits = strip_separators(raw)
    if _SHORT.fullmatch(digits):
        return "short", digits
    if _ARTICLE.fullmatch(digits):
        return "full", digits
    raise InvalidQuery(raw)


def normalize_article(raw: str) -> str | None:
    digits = strip_separators(raw)
    return digits if _ARTICLE.fullmatch(digits) else None


def short_code(article_code: str) -> str:
    return article_code[-5:]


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
            if part is not None and _ARTICLE.fullmatch(part):
                if part not in valid:
                    valid.append(part)
            else:
                invalid.append(part[:20])
    return valid, invalid
