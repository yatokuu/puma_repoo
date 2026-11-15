"""The list of boxes and what is in each."""

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kb
from bot import services
from bot import text as ru
from bot.handlers.common import Member, done, show

router = Router(name="boxes")
router.callback_query.filter(Member())

MAX_SHOWN = 300  # one message holds about 400 eight-digit articles


async def show_boxes(target: Message, db, page: int = 0, edit: bool = False) -> None:
    boxes = await services.list_boxes(db)
    if not boxes:
        await show(
            target, "Коробок пока нет. Нажмите «Добавить», чтобы создать первую.", None, edit
        )
        return
    total = sum(count for _, count in boxes)
    await show(
        target,
        f"📦 <b>Коробки</b>: {len(boxes)}, {ru.articles_word(total)}\nВыберите коробку:",
        kb.boxes_page(boxes, page),
        edit,
    )


@router.callback_query(F.data.startswith("bxp:"))
async def page(cb: CallbackQuery, db) -> None:
    await done(cb)
    await show_boxes(cb.message, db, int(cb.data.split(":", 1)[1]), edit=True)


@router.callback_query(F.data.startswith("rmlist:"))
async def remove_list(cb: CallbackQuery, db) -> None:
    _, label, box_page, page = cb.data.split(":")
    articles = await services.box_articles(db, label)
    await done(cb)
    if not articles:
        await show_boxes(cb.message, db, int(box_page), edit=True)
        return
    pages = kb.pick_pages(len(articles))
    page_no = min(max(int(page), 0), pages - 1)
    where = f"\nСтраница {page_no + 1} из {pages}" if pages > 1 else ""
    await show(
        cb.message,
        f"🗑 Коробка <b>{ru.esc(label)}</b>: {ru.articles_word(len(articles))}.\n"
        f"Какой артикул убрать?{where}",
        kb.remove_pick(label, articles, int(box_page), page_no),
        True,
    )


@router.callback_query(F.data.startswith("bx:"))
async def detail(cb: CallbackQuery, db) -> None:
    _, label, page_no = cb.data.split(":", 2)
    articles = await services.box_articles(db, label)
    await done(cb)
    if not articles:
        await show_boxes(cb.message, db, int(page_no), edit=True)
        return
    shown = "\n".join(f"<code>{a}</code>" for a in articles[:MAX_SHOWN])
    more = f"\n… и ещё {len(articles) - MAX_SHOWN}" if len(articles) > MAX_SHOWN else ""
    await show(
        cb.message,
        f"📦 Коробка <b>{ru.esc(label)}</b>: {ru.articles_word(len(articles))}\n\n{shown}{more}",
        kb.box_detail(label, int(page_no)),
        True,
    )
