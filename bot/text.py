"""Russian wording. Messages use Telegram HTML; anything typed by a person goes through esc()."""

import re
from html import escape as esc

ASK_CODE = "Здравствуйте! Введите код магазина, чтобы продолжить."
BAD_CODE = "Код не найден. Проверьте и отправьте ещё раз."
TOO_MANY = "Слишком много попыток. Попробуйте через несколько минут."
BLOCKED = "Доступ закрыт. Обратитесь к владельцу магазина."
OWNER_ONLY = "Эта команда доступна только владельцу магазина."
SEARCH_HINT = "Введите последние <b>5 цифр</b> артикула или все 8 цифр. Если номер один у двух вещей, выберите нужную из списка."
NOT_DIGITS = (
    "Не похоже на артикул. Введите 5 цифр (конец артикула), все 8 цифр "
    "или артикул с названием, например 87305_брюки."
)
CANCELLED = "Отменено."
ERROR = "Что-то пошло не так. Попробуйте ещё раз."

HELP_MEMBER = (
    "<b>Как пользоваться</b>\n\n"
    "🔍 <b>Поиск.</b> Просто отправьте последние 5 цифр артикула или все 8. "
    "Бот ответит, в какой коробке он лежит.\n\n"
    "➕ <b>Добавить.</b> Нажмите «Добавить», пришлите один или несколько артикулов "
    "(каждый с новой строки), выберите коробку и подтвердите. "
    "Артикулы с пометкой «нет в базе» проверьте: возможна опечатка.\n\n"
    "↩️ <b>Ошиблись?</b> После сохранения есть кнопка «Отменить» (15 минут). "
    "Убрать артикул: «Коробки», выберите коробку, «Убрать артикул».\n\n"
    "📦 <b>Коробки.</b> Список всех коробок и что в каждой."
)
HELP_OWNER = (
    "\n\n<b>Для владельца</b>\n"
    "/export — прислать Excel со всеми данными\n"
    "/staff — кто имеет доступ, закрыть или открыть доступ\n"
    "При удалениях вам приходит уведомление с кнопкой «Восстановить»."
)


def plural(n: int, one: str, few: str, many: str) -> str:
    m, d = n % 100, n % 10
    if 10 < m < 20:
        return many
    if d == 1:
        return one
    return few if 1 < d < 5 else many


def articles_word(n: int) -> str:
    return f"{n} {plural(n, 'артикул', 'артикула', 'артикулов')}"


def boxes_phrase(boxes: list[str]) -> str:
    """«коробка 32» / «коробки 1 и 5» / «коробки 1, 5 и 7»."""
    tags = [f"<b>{esc(b)}</b>" for b in boxes]
    if len(tags) == 1:
        return f"коробка {tags[0]}"
    return f"коробки {', '.join(tags[:-1])} и {tags[-1]}"


def welcome(name: str, shop: str, owner: bool) -> str:
    who = f"{esc(name)}, " if name else ""
    return (
        f"{who}вы в магазине «{esc(shop)}».\n\n"
        "Чтобы найти товар, просто отправьте последние 5 цифр артикула.\n"
        "Как пользоваться: /help" + ("\nВы владелец: /staff и /export." if owner else "")
    )


_PLACE_PATTERNS = (
    (re.compile(r"ЗАЛ КОР (\d+)"), r"Зал_Склад коробка \1"),
    (re.compile(r"ЗАЛ СТ(\d+) ПОЛКА (\d+)"), r"Зал_Склад стеллаж \1 полка \2"),
    (re.compile(r"РЯД (\d+) КОР (\d+)"), r"Склад \1 ряд коробка \2"),
    (re.compile(r"РЯД (\d+) СТЕНКА (\d+)"), r"Склад \1 ряд стенка \2"),
)


def place_name(label: str) -> str:
    """Stored label -> how a person reads it: «Склад 3 ряд коробка 22». Unknown labels stay as is."""
    for pattern, template in _PLACE_PATTERNS:
        if pattern.fullmatch(label):
            return pattern.sub(template, label)
    return label


def places(boxes: list[str]) -> str:
    """Each place on its own line, bold, so the eye lands on it first."""
    return "\n".join(f"📍 <b>{esc(place_name(b))}</b>" for b in boxes)


def search_result(query: str, kind: str, hits: list) -> str:
    """The plain-text answer (used when RESULT_STYLE=text, or if the picture cannot be made)."""
    if not hits:
        return f"По «{esc(query)}» ничего не найдено.\nЕсли товар новый, добавьте его в коробку."
    if len(hits) == 1:
        h = hits[0]
        return f"{places(h.boxes)}\n\nАртикул <code>{h.article_code}</code>"
    head = f"Найдено: {articles_word(len(hits))}"
    if kind == "short":
        head += f" ({esc(query)})"
    blocks = [f"{places(h.boxes)}\n<code>{h.article_code}</code>" for h in hits]
    return head + "\n\n" + "\n\n".join(blocks)


def pick_prompt(query: str, n: int) -> str:
    return f"🔍 {articles_word(n)} с номером <code>{esc(query)}</code>. Выберите нужный:"


def search_caption(hits: list) -> str:
    """Under the picture: the same facts as text, so an article number can be copied."""
    if len(hits) == 1:
        return f"Артикул <code>{hits[0].article_code}</code>"
    shown = hits[:12]
    lines = [f"<code>{h.article_code}</code> → {boxes_phrase(h.boxes)}" for h in shown]
    if len(hits) > len(shown):
        lines.append(f"… и ещё {len(hits) - len(shown)}. Уточните запрос, чтобы найти точнее.")
    return "\n".join(lines)


def preview(articles: list[str], box: str, unknown: list[str], present: list[str]) -> str:
    lines = [f"Добавить в коробку <b>{esc(box)}</b>: {articles_word(len(articles))}?"]
    if present:
        lines.append(f"Уже в этой коробке: {len(present)}, пропущу.")
    if unknown:
        shown = ", ".join(f"<code>{a}</code>" for a in unknown[:10])
        more = f" и ещё {len(unknown) - 10}" if len(unknown) > 10 else ""
        lines.append(f"\n⚠️ Нет в базе, проверьте на опечатки: {shown}{more}")
    return "\n".join(lines)


def saved(added: int, box: str, already: int, minutes: int) -> str:
    extra = f"\nУже были в коробке: {already}." if already else ""
    return f"✅ Добавлено в коробку <b>{esc(box)}</b>: {articles_word(added)}.{extra}\nОшиблись? Отмена доступна {minutes} минут."


def undone(n: int, box: str) -> str:
    return f"↩️ Отменено: {articles_word(n)} убрано из коробки {esc(box)}."


def owner_undo(who: str, n: int, box: str) -> str:
    return f"Отмена добавления\nКоробка {esc(box)}: {articles_word(n)}\nКто: {esc(who)}"


def owner_remove(who: str, article: str, box: str) -> str:
    return f"Убрано из коробки {esc(box)}: {article}\nКто: {esc(who)}"


def restored(article: str, box: str) -> str:
    return f"Восстановлено: {article} в коробке {esc(box)}."


def export_caption(shop: str, records: int) -> str:
    return f"{esc(shop)}: {records} {plural(records, 'запись', 'записи', 'записей')}."
