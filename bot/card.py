"""Search result as a picture: one big card per article, the box number as large as possible.

Pure Pillow, no network. Manrope (OFL, the same font as the mini app) ships in bot/assets.
"""

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).parent / "assets"

# Telegram shows the picture about as wide as the phone screen, so every size below is chosen to
# stay readable at that width: one result per row, the article as big as the number allows.
WIDTH, PAD, GAP = 1000, 32, 20
ROW_H = 250  # a result in a list: box on the left, article on the right
HERO_H = 420  # a single result: the box number as large as possible
MAX_ROWS = 5
HEADER_H = 96
SPLIT = 500  # x (inside a row) where the article column starts

BG = "#172231"
CARD = "#2f4660"
EDGE = "#4b6b8d"
LABEL = "#c9d6e6"
WHITE = "#ffffff"
LINK = "#8fb7ea"
MUTED = "#9fb0c4"


@lru_cache(maxsize=64)
def _font(kind: str, size: int, weight: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(ASSETS / f"manrope-{kind}.ttf"), size)
    font.set_variation_by_axes([weight])
    return font


def _runs(text: str) -> list[tuple[str, str]]:
    """Split text into pieces by script: the Cyrillic subset has no digits, the Latin has no Cyrillic."""
    out: list[tuple[str, str]] = []
    for ch in text:
        kind = "cyrillic" if ord(ch) >= 0x400 else "latin"
        if out and out[-1][0] == kind:
            out[-1] = (kind, out[-1][1] + ch)
        else:
            out.append((kind, ch))
    return out


def _width(text: str, size: int, weight: int, spacing: int = 0) -> float:
    total = sum(_font(k, size, weight).getlength(chunk) for k, chunk in _runs(text))
    return total + spacing * max(len(text) - 1, 0)


def _fit(text: str, size: int, weight: int, max_width: float) -> int:
    """Largest font size (up to `size`) at which the text still fits `max_width`."""
    while size > 24 and _width(text, size, weight) > max_width:
        size -= 2
    return size


def _draw(
    d: ImageDraw.ImageDraw,
    x: float,
    baseline: float,
    text: str,
    size: int,
    weight: int,
    fill: str,
    spacing: int = 0,
) -> float:
    """Draw text starting at x; returns the x where it ended."""
    for kind, chunk in _runs(text):
        font = _font(kind, size, weight)
        if spacing:
            for ch in chunk:
                d.text((x, baseline), ch, font=font, fill=fill, anchor="ls")
                x += font.getlength(ch) + spacing
        else:
            d.text((x, baseline), chunk, font=font, fill=fill, anchor="ls")
            x += font.getlength(chunk)
    return x


def _centered(
    d, cx: float, baseline: float, text: str, size: int, weight: int, fill: str, spacing: int = 0
) -> None:
    _draw(
        d, cx - _width(text, size, weight, spacing) / 2, baseline, text, size, weight, fill, spacing
    )


def _number(
    d: ImageDraw.ImageDraw,
    cx: float,
    baseline: float,
    boxes: list[str],
    max_w: float,
    top_size: int,
) -> None:
    """The box number(s): one number, or «1 и 5» (never glued, so 1 and 5 do not read as 15)."""
    sep = " и "
    for size in range(top_size, 40, -6):
        sep_size = int(size * 0.34)
        parts = [_width(b, size, 800) for b in boxes]
        total = sum(parts) + _width(sep, sep_size, 700) * (len(boxes) - 1)
        if total <= max_w:
            break
    x = cx - total / 2
    for i, label in enumerate(boxes):
        x = _draw(d, x, baseline, label, size, 800, WHITE)
        if i < len(boxes) - 1:
            x = _draw(d, x, baseline, sep, sep_size, 700, MUTED)


def _title(hits: list, shown: int, query: str, kind: str) -> str:
    n = len(hits)
    word = (
        "артикул"
        if n % 10 == 1 and n % 100 != 11
        else ("артикула" if 1 < n % 10 < 5 and not 10 < n % 100 < 20 else "артикулов")
    )
    title = f"Найдено: {n} {word}"
    if kind == "short":
        title += f" ({query})"
    return title + (f", показаны {shown}" if shown < n else "")


def render(hits: list, query: str, kind: str) -> bytes:
    """hits: objects with .article_code and .boxes. Returns a PNG."""
    shown = hits[:MAX_ROWS]
    hero = len(hits) == 1
    card_h = HERO_H if hero else ROW_H
    header = 0 if hero else HEADER_H
    height = PAD + header + len(shown) * card_h + (len(shown) - 1) * GAP + PAD

    img = Image.new("RGB", (WIDTH, height), BG)
    d = ImageDraw.Draw(img)
    if header:
        _draw(d, PAD, PAD + 56, _title(hits, len(shown), query, kind), 44, 600, MUTED)

    x0, x1 = PAD, WIDTH - PAD
    for i, hit in enumerate(shown):
        y0 = PAD + header + i * (card_h + GAP)
        y1 = y0 + card_h
        d.rounded_rectangle((x0, y0, x1, y1), radius=40, fill=CARD, outline=EDGE, width=3)
        label = "КОРОБКА" if len(hit.boxes) == 1 else "КОРОБКИ"
        if hero:
            cx = (x0 + x1) / 2
            _centered(d, cx, y0 + 84, label, 42, 600, LABEL, spacing=8)
            _number(
                d, cx, y0 + 84 + (card_h - 84 - 100) / 2 + 260 * 0.36, hit.boxes, x1 - x0 - 80, 260
            )
            _centered(d, cx, y1 - 52, hit.article_code, _fit(hit.article_code, 76, 700, x1 - x0 - 80), 700, LINK)
        else:
            lx = x0 + (SPLIT - x0) / 2  # centre of the box column
            _centered(d, lx, y0 + 62, label, 34, 600, LABEL, spacing=6)
            _number(d, lx, y1 - 40, hit.boxes, SPLIT - x0 - 60, 140)
            d.line((SPLIT, y0 + 44, SPLIT, y1 - 44), fill=EDGE, width=3)
            rx = (SPLIT + x1) / 2  # centre of the article column
            _centered(
                d, rx, (y0 + y1) / 2 + 68 * 0.36, hit.article_code,
                _fit(hit.article_code, 68, 700, x1 - SPLIT - 40), 700, LINK,
            )

    buffer = BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()
