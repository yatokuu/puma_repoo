"""Owner-only: Excel export, who has access, restoring a removed article."""

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from bot import exporter, services
from bot import keyboards as kb
from bot import text as ru
from bot.config import Settings
from bot.handlers.common import Member, Owner, done, show

router = Router(name="owner")


@router.message(Command("export", "staff"), ~Owner())
async def not_owner(message: Message) -> None:
    await message.answer(ru.OWNER_ONLY)


@router.message(Command("export"), Owner())
async def export(message: Message, db, settings: Settings) -> None:
    data, records = await exporter.export_workbook(db)
    name = f"{settings.shop_name.lower().replace(' ', '_')}_{datetime.now(UTC):%Y-%m-%d}.xlsx"
    await message.answer_document(
        BufferedInputFile(data, filename=name),
        caption=ru.export_caption(settings.shop_name, records),
    )


def _staff_text(users: list) -> str:
    staff = [u for u in users if u.role != "owner"]
    if not staff:
        return "Пока никто, кроме владельцев, не входил по коду."
    return (
        f"Доступ имеют: {len(staff)}.\n"
        "Нажмите на имя, чтобы закрыть доступ (⛔) или открыть снова (✅)."
    )


@router.message(Command("staff"), Owner())
async def staff(message: Message, db) -> None:
    users = await services.list_users(db)
    await message.answer(_staff_text(users), reply_markup=kb.staff_list(users))


@router.callback_query(F.data.startswith("staff:"), Owner())
async def toggle(cb: CallbackQuery, db) -> None:
    user = await services.toggle_user(db, int(cb.data.split(":", 1)[1]))
    await done(cb, "Доступ закрыт" if user and not user.active else "Доступ открыт")
    users = await services.list_users(db)
    await show(cb.message, _staff_text(users), kb.staff_list(users), True)


@router.callback_query(F.data.startswith("restore:"), Member())
async def restore(cb: CallbackQuery, db, user) -> None:
    if user.role != "owner":
        await done(cb, "Это действие доступно владельцу.", alert=True)
        return
    try:
        article, box = await services.restore_removed(
            db, user.telegram_id, cb.data.split(":", 1)[1]
        )
    except services.DomainError as exc:
        await done(cb, exc.message, alert=True)
        return
    await done(cb, "Восстановлено")
    await show(cb.message, ru.restored(article, box), None, True)
