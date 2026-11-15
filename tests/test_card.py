from io import BytesIO

from PIL import Image

from bot import card
from bot.services import ArticleHit


def _png(hits, kind="short"):
    return Image.open(BytesIO(card.render(hits, "74301", kind)))


def test_one_result_per_row():
    one = _png([ArticleHit("52660301", ["32"])], "full")
    assert one.format == "PNG" and one.width == 1000
    three = _png([ArticleHit(f"6297430{i}", [str(i)]) for i in range(3)])
    two = _png([ArticleHit(f"6297430{i}", [str(i)]) for i in range(2)])
    assert three.height - two.height == card.ROW_H + card.GAP  # rows stack, one under another
    many = _png([ArticleHit(f"6297{i:04d}", [str(i)]) for i in range(40)])
    assert many.height < 1700  # capped at five rows, well inside Telegram's picture limits


def test_two_boxes_long_label_and_cyrillic_box():
    assert _png([ArticleHit("52658101", ["1", "5"])]).width == 1000
    assert _png([ArticleHit("52658101", ["A1-12", "КОР-7"])]).width == 1000
