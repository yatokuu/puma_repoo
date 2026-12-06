"""Searching (any 5 or 8 digits typed in the chat) and removing an article from a box."""

import asyncio
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import default_state
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from bot import card, codes, services
from bot import keyboards as kb
from bot import text as ru
from bot.config import Settings
from bot.handlers import add
from bot.handlers.common import Member, done, notify_owners, show

log = logging.getLogger("puma_bot")
router = Router(name="search")
router.message.filter(Member())
router.callback_query.filter(Member())


@router.message(default_state, F.text, ~F.text.startswith("/"))
async def free_text(message: Message, state: FSMContext, db, user, settings: Settings) -> None:
    query = message.text.strip()
    try:
        kind, hits = await services.search(db, query)
    except services.DomainError:
        valid, invalid = codes.parse_articles(query)
        if len(valid) >= 2 and not invalid:  # a pasted list: offer to put it in a box
            await add.begin(message, state, articles=valid, db=db, user=user)
        else:
            await message.answer(ru.NOT_DIGITS, reply_markup=kb.main_menu())
        return
    digits = codes.classify_query(query)[1]
    if kind == "short" and len(hits) > 1:  # one number, several garments: ask which one
        await message.answer(ru.pick_prompt(digits, len(hits)), reply_markup=kb.article_picker(hits))
        return
    await reply_hits(message, hits, digits, kind, settings)


async def reply_hits(message: Message, hits: list, digits: str, kind: str, settings: Settings) -> None:
    if hits and settings.result_style == "image":
        try:
            png = await asyncio.to_thread(card.render, hits, digits, kind)
            await message.answer_photo(
                BufferedInputFile(png, filename="box.png"),
                caption=ru.search_caption(hits),
                reply_markup=kb.main_menu(),  # keeps the bottom buttons in front of the person
            )
            return
        except Exception:
            log.exception("Card failed, sending plain text")
    await message.answer(
        ru.search_result(digits, kind, hits),
        reply_markup=kb.search_buttons(hits, digits, kind) or kb.main_menu(),
    )


@router.callback_query(F.data.startswith("pk:"))
async def pick_article(cb: CallbackQuery, db, settings: Settings) -> None:
    code = cb.data.split(":", 1)[1]
    hit = await services.get_article(db, code)
    await done(cb)
    if hit is None:
        await cb.message.answer("Такого артикула уже нет.", reply_markup=kb.main_menu())
        return
    await reply_hits(cb.message, [hit], code, "full", settings)


@router.callback_query(F.data.startswith("rmc:"))
async def remove_confirm(cb: CallbackQuery) -> None:
    _, article, box, box_page, page = cb.data.split(":")
    await done(cb)
    await show(
        cb.message,
        f"Убрать <code>{article}</code> из коробки <b>{ru.esc(box)}</b>?",
        kb.remove_confirm(article, box, int(box_page), int(page)),
        True,
    )


@router.callback_query(F.data.startswith("rmy:"))
async def remove_do(cb: CallbackQuery, bot: Bot, db, user, settings: Settings) -> None:
    _, article, box, box_page, page = cb.data.split(":")
    try:
        result = await services.remove_location(db, user.telegram_id, article, box)
    except services.DomainError as exc:
        await done(cb, exc.message, alert=True)
        return
    await done(cb, "Убрано")
    await show(
        cb.message,
        f"🗑 Убрано из коробки <b>{ru.esc(box)}</b>: <code>{article}</code>",
        kb.after_remove(box, int(box_page), int(page)),
        True,
    )
    await notify_owners(
        bot,
        db,
        settings,
        user.telegram_id,
        ru.owner_remove(user.name or "сотрудник", article, result.box),
        kb.restore_button(result.audit_id),
    )


@router.callback_query(F.data == "gone")
async def gone(cb: CallbackQuery) -> None:
    await done(cb)
    try:
        await cb.message.delete()
    except TelegramAPIError:  # already deleted or too old
        log.debug("Could not delete the message")


@router.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery) -> None:
    await done(cb)
