"""Commands and menu buttons. They work from any point of a flow and reset it."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot import text as ru
from bot.handlers import add, boxes
from bot.handlers.common import Member
from bot.keyboards import BTN_ADD, BTN_BOXES, BTN_SEARCH, main_menu

router = Router(name="menu")
router.message.filter(Member())


@router.message(Command("help"))
async def help_(message: Message, state: FSMContext, user) -> None:
    await state.clear()
    await message.answer(
        ru.HELP_MEMBER + (ru.HELP_OWNER if user.role == "owner" else ""),
        reply_markup=main_menu(),
    )


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(ru.CANCELLED, reply_markup=main_menu())


@router.message(F.text == BTN_SEARCH)
async def search_hint(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(ru.SEARCH_HINT, reply_markup=main_menu())


@router.message(Command("add"))
@router.message(F.text == BTN_ADD)
async def add_command(message: Message, state: FSMContext) -> None:
    await add.begin(message, state)


@router.message(Command("boxes"))
@router.message(F.text == BTN_BOXES)
async def boxes_command(message: Message, state: FSMContext, db) -> None:
    await state.clear()
    await boxes.show_boxes(message, db)


@router.message(Command("menu"))
async def menu(message: Message, state: FSMContext) -> None:
    """Brings the bottom buttons back if they were hidden."""
    await state.clear()
    await message.answer("Кнопки внизу экрана 👇", reply_markup=main_menu())
