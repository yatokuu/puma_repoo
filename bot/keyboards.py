"""Keyboards. Callback data stays under Telegram's 64 bytes: a prefix and short ids."""

from aiogram.types import InlineKeyboardButton as Btn
from aiogram.types import InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

BTN_SEARCH = "🔍 Поиск"
BTN_ADD = "➕ Добавить"
BTN_BOXES = "📦 Коробки"
MENU_TEXTS = {BTN_SEARCH, BTN_ADD, BTN_BOXES}

PAGE_SIZE = 20  # box buttons per page (4 columns x 5 rows)


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SEARCH)],  # full width: the button used in a rush
            [KeyboardButton(text=BTN_BOXES), KeyboardButton(text=BTN_ADD)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Последние 5 цифр артикула",
    )


def markup(*rows: list[Btn]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])


def cancel_row() -> list[Btn]:
    return [Btn(text="✖ Отмена", callback_data="abort")]


# -- search results ----------------------------------------------------------------------------


def search_buttons(hits: list, query: str, kind: str) -> InlineKeyboardMarkup | None:
    """No buttons under found results: nothing there can be pressed by accident."""
    if hits:
        return None
    add = f"addart:{query}" if kind == "full" else "addstart"
    return markup([Btn(text="➕ Добавить в коробку", callback_data=add)])


def article_picker(hits: list) -> InlineKeyboardMarkup:
    """Several articles share the typed number: one button each, tap the one you mean."""
    return markup(*[[Btn(text=h.article_code, callback_data=f"pk:{h.article_code}")] for h in hits])


PICK_PAGE = 20  # articles per page in the removal picker (two per row)


def pick_pages(total: int) -> int:
    return max(1, -(-total // PICK_PAGE))


def remove_pick(label: str, articles: list[str], box_page: int, page: int) -> InlineKeyboardMarkup:
    """Which article to take out of this box. Every article is reachable: pages of 20."""
    pages = pick_pages(len(articles))
    page = min(max(page, 0), pages - 1)
    chunk = articles[page * PICK_PAGE : (page + 1) * PICK_PAGE]
    buttons = [Btn(text=a, callback_data=f"rmc:{a}:{label}:{box_page}:{page}") for a in chunk]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(Btn(text="◀", callback_data=f"rmlist:{label}:{box_page}:{page - 1}"))
        nav.append(Btn(text=f"{page + 1}/{pages}", callback_data="noop"))
        if page < pages - 1:
            nav.append(Btn(text="▶", callback_data=f"rmlist:{label}:{box_page}:{page + 1}"))
        rows.append(nav)
    return markup(*rows, [Btn(text="◀ К коробке", callback_data=f"bx:{label}:{box_page}")])


def remove_confirm(article: str, box: str, box_page: int, page: int) -> InlineKeyboardMarkup:
    return markup(
        [Btn(text="🗑 Да, убрать", callback_data=f"rmy:{article}:{box}:{box_page}:{page}")],
        [Btn(text="◀ Назад", callback_data=f"rmlist:{box}:{box_page}:{page}")],
    )


def after_remove(box: str, box_page: int, page: int) -> InlineKeyboardMarkup:
    return markup(
        [Btn(text="🗑 Убрать ещё", callback_data=f"rmlist:{box}:{box_page}:{page}")],
        [Btn(text="◀ К коробке", callback_data=f"bx:{box}:{box_page}")],
    )


# -- add flow ----------------------------------------------------------------------------------


def pick_box(recent: list[str], new_label: str) -> InlineKeyboardMarkup:
    rows = (
        [[Btn(text=f"📦 {b}", callback_data=f"addbox:{b}") for b in recent[:3]]] if recent else []
    )
    if len(recent) > 3:
        rows.append([Btn(text=f"📦 {b}", callback_data=f"addbox:{b}") for b in recent[3:5]])
    if new_label:
        rows.append(
            [Btn(text=f"➕ Новая коробка {new_label}", callback_data=f"addbox:{new_label}")]
        )
    rows.append(cancel_row())
    return markup(*rows)


def confirm_save(box: str) -> InlineKeyboardMarkup:
    return markup(
        [Btn(text=f"✅ Сохранить в коробку {box}", callback_data="save")],
        [Btn(text="✏️ Другая коробка", callback_data="rebox"), *cancel_row()],
    )


def undo_button(batch_id: str) -> InlineKeyboardMarkup:
    return markup([Btn(text="↩️ Отменить", callback_data=f"undo:{batch_id}")])


def restore_button(audit_id: str) -> InlineKeyboardMarkup:
    return markup([Btn(text="↩️ Восстановить", callback_data=f"restore:{audit_id}")])


# -- boxes -------------------------------------------------------------------------------------


def boxes_page(boxes: list[tuple[str, int]], page: int) -> InlineKeyboardMarkup:
    pages = max(1, -(-len(boxes) // PAGE_SIZE))
    page = min(max(page, 0), pages - 1)
    chunk = boxes[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
    buttons = [Btn(text=label, callback_data=f"bx:{label}:{page}") for label, _ in chunk]
    rows = [buttons[i : i + 4] for i in range(0, len(buttons), 4)]
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(Btn(text="◀", callback_data=f"bxp:{page - 1}"))
        nav.append(Btn(text=f"{page + 1}/{pages}", callback_data="noop"))
        if page < pages - 1:
            nav.append(Btn(text="▶", callback_data=f"bxp:{page + 1}"))
        rows.append(nav)
    return markup(*rows)


def box_detail(label: str, page: int) -> InlineKeyboardMarkup:
    return markup(
        [Btn(text="➕ Добавить в эту коробку", callback_data=f"addto:{label}")],
        [Btn(text="🗑 Убрать артикул", callback_data=f"rmlist:{label}:{page}:0")],
        [Btn(text="◀ Все коробки", callback_data=f"bxp:{page}")],
    )


def staff_list(users: list) -> InlineKeyboardMarkup:
    rows = []
    for u in users:
        if u.role == "owner":
            continue
        label = f"{'✅' if u.active else '⛔'} {u.name or u.telegram_id}"
        rows.append([Btn(text=label[:40], callback_data=f"staff:{u.telegram_id}")])
    return markup(*rows)
