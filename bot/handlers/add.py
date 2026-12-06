"""Adding articles to a box: articles -> box -> confirm -> saved (with an undo button)."""

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import codes, services
from bot import keyboards as kb
from bot import text as ru
from bot.config import Settings
from bot.handlers.common import Member, done, notify_owners, show

router = Router(name="add")
router.message.filter(Member())
router.callback_query.filter(Member())


class AddFlow(StatesGroup):
    articles = State()
    box = State()
    confirm = State()


PROMPT_ARTICLES = (
    "Пришлите артикулы (5 цифр; если номер один у двух вещей, добавьте название: 87305_брюки): один или список, каждый с новой строки. "
    "Можно вставить сразу весь список."
)


async def begin(
    target: Message,
    state: FSMContext,
    articles: list[str] | None = None,
    box: str | None = None,
    edit: bool = False,
    db=None,
    user=None,
) -> None:
    """Start the add flow. With articles already known (pasted list) it goes straight to the box."""
    await state.clear()
    await state.update_data(articles=articles or [], box=box)
    if not articles:
        await state.set_state(AddFlow.articles)
        head = f"Добавляем в коробку <b>{box}</b>. " if box else ""
        await show(target, head + PROMPT_ARTICLES, kb.markup(kb.cancel_row()), edit)
        return
    if box:
        await ask_confirm(target, state, db, edit)
    else:
        await ask_box(target, state, db, user, edit)


async def ask_box(target: Message, state: FSMContext, db, user, edit: bool = False) -> None:
    data = await state.get_data()
    recent = await services.recent_boxes(db, user.telegram_id)
    new_label = services.next_box_label(await services.list_boxes(db))
    await state.set_state(AddFlow.box)
    await show(
        target,
        f"Принято: {ru.articles_word(len(data['articles']))}.\n"
        "В какое место? Выберите ниже или пришлите название, например РЯД 3 КОР 5.",
        kb.pick_box(recent, new_label),
        edit,
    )


async def ask_confirm(target: Message, state: FSMContext, db, edit: bool = False) -> None:
    data = await state.get_data()
    unknown, present = await services.check_articles(db, data["articles"], data["box"])
    await state.set_state(AddFlow.confirm)
    await show(
        target,
        ru.preview(data["articles"], data["box"], unknown, present),
        kb.confirm_save(data["box"]),
        edit,
    )


@router.message(AddFlow.articles, F.text)
async def got_articles(message: Message, state: FSMContext, db, user) -> None:
    valid, invalid = codes.parse_articles(message.text)
    if invalid:
        shown = ", ".join(f"<code>{ru.esc(i)}</code>" for i in invalid[:10])
        await message.answer(
            f"Это не артикулы (нужно 5 цифр или 87305_брюки): {shown}\nИсправьте и пришлите список ещё раз.",
            reply_markup=kb.markup(kb.cancel_row()),
        )
        return
    if not valid:
        await message.answer(
            "Не вижу артикулов. Пришлите 5 цифр.", reply_markup=kb.markup(kb.cancel_row())
        )
        return
    if len(valid) > services.MAX_BATCH:
        await message.answer(f"Не больше {services.MAX_BATCH} артикулов за раз. Пришлите меньше.")
        return
    await state.update_data(articles=valid)
    if (await state.get_data()).get("box"):
        await ask_confirm(message, state, db)
    else:
        await ask_box(message, state, db, user)


@router.message(AddFlow.box, F.text)
async def got_box_text(message: Message, state: FSMContext, db) -> None:
    box = codes.normalize_box(message.text)
    if box is None:
        await message.answer("Название места: до 20 знаков, буквы, цифры, пробел или дефис.")
        return
    await state.update_data(box=box)
    await ask_confirm(message, state, db)


@router.message(AddFlow.confirm, F.text)
async def confirm_hint(message: Message) -> None:
    await message.answer("Нажмите «Сохранить» или «Отмена» под сообщением выше.")


@router.callback_query(AddFlow.box, F.data.startswith("addbox:"))
async def picked_box(cb: CallbackQuery, state: FSMContext, db) -> None:
    await state.update_data(box=cb.data.split(":", 1)[1])
    await done(cb)
    await ask_confirm(cb.message, state, db, edit=True)


@router.callback_query(AddFlow.confirm, F.data == "rebox")
async def change_box(cb: CallbackQuery, state: FSMContext, db, user) -> None:
    await done(cb)
    await ask_box(cb.message, state, db, user, edit=True)


@router.callback_query(AddFlow.confirm, F.data == "save")
async def save(cb: CallbackQuery, state: FSMContext, db, user, settings: Settings) -> None:
    data = await state.get_data()
    try:
        result = await services.add_to_box(db, user.telegram_id, data["articles"], data["box"])
    except services.DomainError as exc:
        await done(cb, exc.message, alert=True)
        return
    await state.clear()
    await done(cb, "Сохранено")
    if result.batch_id is None:
        await show(
            cb.message, f"Все эти артикулы уже в коробке <b>{ru.esc(result.box)}</b>.", None, True
        )
        return
    await show(
        cb.message,
        ru.saved(
            result.assignments_added,
            result.box,
            result.already_assigned,
            settings.undo_window_minutes,
        ),
        kb.undo_button(result.batch_id),
        True,
    )


@router.callback_query(F.data == "abort")
async def abort(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await done(cb)
    await show(cb.message, ru.CANCELLED, None, True)


@router.callback_query(F.data == "addstart")
async def add_start(cb: CallbackQuery, state: FSMContext) -> None:
    await done(cb)
    await begin(cb.message, state)


@router.callback_query(F.data.startswith("addart:"))
async def add_article(cb: CallbackQuery, state: FSMContext, db, user) -> None:
    await done(cb)
    code = codes.normalize_article(cb.data.split(":", 1)[1])
    await begin(cb.message, state, [code] if code else None, db=db, user=user)


@router.callback_query(F.data.startswith("addto:"))
async def add_to_this_box(cb: CallbackQuery, state: FSMContext) -> None:
    await done(cb)
    await begin(cb.message, state, box=cb.data.split(":", 1)[1])


@router.callback_query(F.data.startswith("undo:"))
async def undo(cb: CallbackQuery, bot: Bot, db, user, settings: Settings) -> None:
    try:
        result = await services.undo_batch(
            db,
            user.telegram_id,
            user.role == "owner",
            cb.data.split(":", 1)[1],
            services.window(settings.undo_window_minutes),
        )
    except services.DomainError as exc:
        await done(cb, exc.message, alert=True)
        return
    await done(cb, "Отменено")
    await show(cb.message, ru.undone(result.removed_assignments, result.box), None, True)
    await notify_owners(
        bot,
        db,
        settings,
        user.telegram_id,
        ru.owner_undo(user.name or "сотрудник", result.removed_assignments, result.box),
    )


__all__ = ["AddFlow", "StateFilter", "begin", "router"]
