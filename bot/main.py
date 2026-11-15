"""Entry point: python -m bot.main   (long polling, exactly one instance)."""

import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent

from bot import db as database
from bot import text as ru
from bot.config import Settings
from bot.handlers import access, add, boxes, menu, owner, search
from bot.handlers.common import AttemptLimiter, DbMiddleware
from bot.importer import seed_if_empty

log = logging.getLogger("puma_bot")


def build_dispatcher(settings: Settings, factory) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp["limiter"] = AttemptLimiter()
    middleware = DbMiddleware(factory, settings.owners)
    dp.message.outer_middleware(middleware)
    dp.callback_query.outer_middleware(middleware)
    # Order matters: commands and menu buttons first, so they work in the middle of a flow.
    for router in (
        access.router,
        menu.router,
        owner.router,
        add.router,
        boxes.router,
        search.router,
    ):
        dp.include_router(router)

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        log.error("Unhandled error", exc_info=event.exception)
        update = event.update
        try:
            if update.callback_query:
                await update.callback_query.answer(ru.ERROR, show_alert=True)
            elif update.message:
                await update.message.answer(ru.ERROR)
        except Exception:  # noqa: BLE001 - nothing more we can do for this update
            log.warning("Could not tell the person about the error")
        return True

    return dp


async def main() -> None:
    settings = Settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    engine, factory = database.make_engine(settings)
    await database.init_db(engine)
    lock = await database.acquire_single_instance(engine)  # noqa: F841 - must stay open
    if settings.seed_on_empty:
        await seed_if_empty(factory, Path(settings.seed_file))

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(settings, factory)
    try:
        await bot.set_my_commands(access.MEMBER_COMMANDS)
        log.info("Bot is polling")
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
