"""Getting in: /start, /id, and the store's access code typed once."""

import hmac
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import BotCommand, BotCommandScopeChat, Message

from bot import services
from bot import text as ru
from bot.config import Settings
from bot.handlers.common import AttemptLimiter, Member
from bot.keyboards import main_menu

log = logging.getLogger("puma_bot")
router = Router(name="access")

MEMBER_COMMANDS = [
    BotCommand(command="start", description="Начать"),
    BotCommand(command="menu", description="Показать кнопки"),
    BotCommand(command="add", description="Добавить товар в коробку"),
    BotCommand(command="boxes", description="Список коробок"),
    BotCommand(command="help", description="Как пользоваться"),
]
OWNER_COMMANDS = [
    *MEMBER_COMMANDS,
    BotCommand(command="export", description="Прислать Excel с данными"),
    BotCommand(command="staff", description="Кто имеет доступ"),
]


async def sync_commands(bot: Bot, chat_id: int, owner: bool) -> None:
    try:  # the owner's menu also lists /export and /staff; best effort
        await bot.set_my_commands(
            OWNER_COMMANDS if owner else MEMBER_COMMANDS, scope=BotCommandScopeChat(chat_id=chat_id)
        )
    except TelegramAPIError:
        log.warning("Could not set the command list")


@router.message(Command("id"))
async def my_id(message: Message) -> None:
    await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>")


@router.message(CommandStart())
async def start(
    message: Message, bot: Bot, state: FSMContext, user, blocked: bool, settings: Settings
):
    await state.clear()
    if blocked:
        await message.answer(ru.BLOCKED)
    elif user is None:
        await message.answer(ru.ASK_CODE)
    else:
        await sync_commands(bot, message.chat.id, user.role == "owner")
        await message.answer(
            ru.welcome(user.name, settings.shop_name, user.role == "owner"),
            reply_markup=main_menu(),
        )


@router.message(F.text, ~Member())
async def enter_code(
    message: Message, bot: Bot, db, blocked: bool, settings: Settings, limiter: AttemptLimiter
):
    """Anyone who is not in yet: whatever they type is treated as the access code."""
    if blocked:
        await message.answer(ru.BLOCKED)
        return
    tg = message.from_user
    if limiter.blocked(tg.id):
        await message.answer(ru.TOO_MANY)
        return
    typed = (message.text or "").strip().casefold().encode()
    if not hmac.compare_digest(typed, settings.access_code.strip().casefold().encode()):
        limiter.record_failure(tg.id)
        await message.answer(ru.BAD_CODE)
        return
    limiter.reset(tg.id)
    user = await services.upsert_user(db, tg.id, tg.full_name, "staff")
    try:  # keep the code out of the chat history; best effort
        await message.delete()
    except TelegramAPIError:
        pass
    await sync_commands(bot, message.chat.id, False)
    await message.answer(ru.welcome(user.name, settings.shop_name, False), reply_markup=main_menu())
