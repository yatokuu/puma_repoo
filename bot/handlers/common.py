"""Shared pieces: per-update database session, access filters, small helpers."""

import logging
import time
from collections import defaultdict, deque
from collections.abc import Callable

from aiogram import BaseMiddleware, Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot import services

log = logging.getLogger("puma_bot")

MAX_BAD_ATTEMPTS = 5
WINDOW_SECONDS = 600


class AttemptLimiter:
    """A few wrong codes per person per window (in memory: the bot is a single process)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._fails: dict[int, deque[float]] = defaultdict(deque)

    def blocked(self, telegram_id: int) -> bool:
        fails = self._fails[telegram_id]
        while fails and self._clock() - fails[0] > WINDOW_SECONDS:
            fails.popleft()
        return len(fails) >= MAX_BAD_ATTEMPTS

    def record_failure(self, telegram_id: int) -> None:
        self._fails[telegram_id].append(self._clock())

    def reset(self, telegram_id: int) -> None:
        self._fails.pop(telegram_id, None)


class DbMiddleware(BaseMiddleware):
    """Opens one database session per update and tells handlers who the person is.

    data["user"] is the active User, or None (a stranger, or someone who was blocked);
    data["blocked"] is True for a blocked person. Owners listed in OWNER_IDS get in without a code.
    """

    def __init__(self, factory, owners: set[int]) -> None:
        self.factory = factory
        self.owners = owners

    async def __call__(self, handler, event, data):
        if isinstance(event, Message) and event.chat.type != "private":
            return None  # the bot works in private chats only
        tg = data.get("event_from_user")
        async with self.factory() as db:
            data["db"] = db
            user = None
            if tg is not None and not tg.is_bot:
                user = await services.get_user(db, tg.id)
                if tg.id in self.owners and (user is None or user.role != "owner"):
                    user = await services.upsert_user(db, tg.id, tg.full_name, "owner")
            data["blocked"] = bool(user and not user.active)
            data["user"] = user if user and user.active else None
            return await handler(event, data)


class Member(Filter):
    async def __call__(self, event, user=None) -> bool:
        return user is not None


class Owner(Filter):
    async def __call__(self, event, user=None) -> bool:
        return user is not None and user.role == "owner"


async def show(
    target: Message, text: str, markup: InlineKeyboardMarkup | None = None, edit: bool = False
) -> None:
    """Edit the message a button was under, or send a new one."""
    if edit:
        try:
            await target.edit_text(text, reply_markup=markup)
            return
        except TelegramBadRequest as exc:
            if "not modified" in str(exc):
                return
            # too old or already gone: fall through and send a fresh message
    await target.answer(text, reply_markup=markup)


async def notify_owners(bot: Bot, db, settings, actor_id: int, text: str, markup=None) -> None:
    """Tell every owner (those in the database and those listed in OWNER_IDS) except the actor."""
    for telegram_id in set(await services.owner_ids(db)) | settings.owners:
        if telegram_id == actor_id:
            continue
        try:
            await bot.send_message(telegram_id, text, reply_markup=markup)
        except TelegramAPIError:
            log.warning("Could not notify an owner")


async def done(cb: CallbackQuery, text: str = "", alert: bool = False) -> None:
    try:
        await cb.answer(text, show_alert=alert)
    except TelegramAPIError:
        pass  # the button was pressed long ago; nothing to answer
