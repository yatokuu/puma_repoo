"""Drive the real dispatcher with fake Telegram updates and a recording session (no network)."""

import re
from datetime import datetime

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import EditMessageText, SendDocument, SendMessage, SendPhoto
from aiogram.types import Message, Update

from bot import services
from bot.config import Settings
from bot.handlers import access, add, boxes, menu, owner, search
from bot.main import build_dispatcher

OWNER, STAFF, CODE = 111, 222, "Sezam-42"


class Recorder(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, dict]] = []
        self._id = 1000

    async def close(self) -> None: ...

    async def stream_content(self, *a, **k): ...

    async def make_request(self, bot, method, timeout=None):
        self.calls.append((type(method).__name__, method.model_dump(exclude_none=True)))
        if isinstance(method, SendMessage | EditMessageText | SendDocument | SendPhoto):
            self._id += 1
            chat_id = getattr(method, "chat_id", 0) or 0
            return Message.model_validate(
                {
                    "message_id": self._id,
                    "date": datetime.now(),
                    "chat": {"id": chat_id, "type": "private"},
                    "text": "x",
                },
                context={"bot": bot},
            )
        return True


class Harness:
    def __init__(self, factory) -> None:
        self.settings = Settings(
            bot_token="123:TEST",
            database_url="sqlite+aiosqlite://",
            access_code=CODE,
            owner_ids=str(OWNER),
            result_style="text",
        )
        for router in (
            access.router,
            menu.router,
            owner.router,
            add.router,
            boxes.router,
            search.router,
        ):
            router._parent_router = None  # routers are module-level: free them for a new dispatcher
        self.dp = build_dispatcher(self.settings, factory)
        self.session = Recorder()
        self.bot = Bot("123:TEST", session=self.session)
        self.n = 0

    def _user(self, uid):
        return {"id": uid, "is_bot": False, "first_name": f"U{uid}"}

    async def say(self, uid: int, text: str) -> list[tuple[str, dict]]:
        self.n += 1
        before = len(self.session.calls)
        update = {
            "update_id": self.n,
            "message": {
                "message_id": self.n,
                "date": datetime.now(),
                "text": text,
                "chat": {"id": uid, "type": "private"},
                "from": self._user(uid),
            },
        }
        await self.dp.feed_update(
            self.bot, Update.model_validate(update, context={"bot": self.bot})
        )
        return self.session.calls[before:]

    async def tap(self, uid: int, data: str) -> list[tuple[str, dict]]:
        self.n += 1
        before = len(self.session.calls)
        update = {
            "update_id": self.n,
            "callback_query": {
                "id": str(self.n),
                "from": self._user(uid),
                "chat_instance": "c",
                "data": data,
                "message": {
                    "message_id": 5,
                    "date": datetime.now(),
                    "text": "old",
                    "chat": {"id": uid, "type": "private"},
                },
            },
        }
        await self.dp.feed_update(
            self.bot, Update.model_validate(update, context={"bot": self.bot})
        )
        return self.session.calls[before:]


def texts(calls):
    """What the person reads: the message text with Telegram's HTML tags removed."""
    raw = " | ".join(p.get("text", "") for n, p in calls if n in ("SendMessage", "EditMessageText"))
    return re.sub(r"<[^>]+>", "", raw)


def buttons(calls):
    out = []
    for n, p in calls:
        kb = p.get("reply_markup") or {}
        for row in kb.get("inline_keyboard", []):
            out += [b["callback_data"] for b in row]
    return out


async def test_full_story(factory, db):
    await services.add_to_box(db, None, ["52660301", "52658101"], "32")
    await services.add_to_box(db, None, ["52658101"], "5")
    h = Harness(factory)

    # a stranger: code needed, wrong code refused, right code lets them in
    assert "код магазина" in texts(await h.say(STAFF, "/start"))
    assert "не найден" in texts(await h.say(STAFF, "wrong"))
    assert "вы в магазине" in texts(await h.say(STAFF, CODE.upper()))  # case does not matter
    assert (await services.get_user(db, STAFF)).role == "staff"

    # search by the last five digits and by two boxes
    reply = texts(await h.say(STAFF, "60301"))
    assert "Место 32" in reply and "52660301" in reply
    two = await h.say(STAFF, "58101")
    assert "Места 5 и 32" in texts(two)
    assert buttons(two) == []  # nothing pressable under a found result
    assert "ничего не найдено" in texts(await h.say(STAFF, "99999"))
    assert "Не похоже" in texts(await h.say(STAFF, "hello"))

    # add: articles -> new box -> confirm -> save -> undo
    assert "Пришлите артикулы" in texts(await h.say(STAFF, "➕ Добавить"))
    assert "не артикулы" in texts(await h.say(STAFF, "123"))  # nothing saved, still asking
    asked = await h.say(STAFF, "11111111\n22222222\n52660301")
    assert "В какое место" in texts(asked) and "addbox:33" in buttons(asked)
    confirm = await h.tap(STAFF, "addbox:33")
    assert "Добавить в коробку 33" in texts(confirm) and "Нет в базе" in texts(confirm).replace(
        "⚠️ ", ""
    )
    assert "save" in buttons(confirm)
    saved = await h.tap(STAFF, "save")
    assert "Добавлено в коробку 33: 3 артикула" in texts(saved)
    batch = next(b for b in buttons(saved) if b.startswith("undo:"))
    assert "Место 33" in texts(await h.say(STAFF, "11111111"))
    undone = await h.tap(STAFF, batch)
    assert "Отменено: 3 артикула" in texts(undone)
    assert any(n == "SendMessage" and p["chat_id"] == OWNER for n, p in undone)  # owner was told
    assert "ничего не найдено" in texts(await h.say(STAFF, "11111111"))

    # pasting a list while idle goes straight to the box question
    assert "В какое место" in texts(await h.say(STAFF, "33333333 44444444"))
    assert "Отменено" in texts(await h.tap(STAFF, "abort"))

    # boxes list and one box
    assert "Коробки" in texts(await h.say(STAFF, "📦 Коробки"))
    assert "52660301" in texts(await h.tap(STAFF, "bx:32:0"))

    # removing: confirm, owner is told and can restore
    box_view = await h.tap(STAFF, "bx:32:0")
    assert "rmlist:32:0:0" in buttons(box_view)
    picker = await h.tap(STAFF, "rmlist:32:0:0")
    assert "rmc:52660301:32:0:0" in buttons(picker)
    assert "Убрать" in texts(await h.tap(STAFF, "rmc:52660301:32:0:0"))
    removed = await h.tap(STAFF, "rmy:52660301:32:0:0")
    assert "rmlist:32:0:0" in buttons(removed)  # «Убрать ещё» brings the picker back
    restore = [b for n, p in removed if p.get("chat_id") == OWNER for b in buttons([(n, p)])]
    assert restore and restore[0].startswith("restore:")
    assert "только владельцу" in texts(await h.say(STAFF, "/export"))
    assert "Восстановлено" in texts(await h.tap(OWNER, restore[0]))
    assert "Место 32" in texts(await h.say(STAFF, "52660301"))

    # owner: gets in without a code, export arrives as a file, can block staff
    assert "вы в магазине" in texts(await h.say(OWNER, "/start"))
    assert any(n == "SendDocument" for n, _ in await h.say(OWNER, "/export"))
    assert f"staff:{STAFF}" in buttons(await h.say(OWNER, "/staff"))
    await h.tap(OWNER, f"staff:{STAFF}")
    assert "Доступ закрыт" in texts(await h.say(STAFF, "60301"))
    await h.tap(OWNER, f"staff:{STAFF}")
    assert "Место 32" in texts(await h.say(STAFF, "60301"))


async def test_too_many_wrong_codes(factory, db):
    h = Harness(factory)
    for _ in range(5):
        await h.say(STAFF, "nope")
    assert "Слишком много" in texts(await h.say(STAFF, CODE))  # even the right code waits


async def test_search_as_picture(factory, db):
    await services.add_to_box(db, None, ["52660301"], "32")
    h = Harness(factory)
    h.settings.result_style = "image"
    await h.say(OWNER, "/start")
    calls = await h.say(OWNER, "60301")
    photos = [p for n, p in calls if n == "SendPhoto"]
    assert len(photos) == 1 and "52660301" in photos[0]["caption"]
    assert not [n for n, _ in calls if n == "SendMessage"]  # one picture, no extra text
    nothing = await h.say(OWNER, "99999")  # not found: plain text with the add button
    assert "ничего не найдено" in texts(nothing) and not [n for n, _ in nothing if n == "SendPhoto"]


async def test_picker_reaches_every_article_in_a_big_box(factory, db):
    articles = [f"7000{n:04d}" for n in range(95)]  # more than the old limit of 60
    await services.add_to_box(db, None, articles[:100], "7")
    h = Harness(factory)
    await h.say(OWNER, "/start")
    seen = set()
    for page in range(5):
        picker = await h.tap(OWNER, f"rmlist:7:0:{page}")
        seen |= {b.split(":")[1] for b in buttons(picker) if b.startswith("rmc:")}
        assert f"Страница {page + 1} из 5" in texts(picker)
    assert seen == set(articles)  # nothing is out of reach
    last = await h.tap(OWNER, "rmlist:7:0:4")
    assert any(b.startswith("rmlist:7:0:3") for b in buttons(last))  # ◀ is there
    assert not any(b.startswith("rmlist:7:0:5") for b in buttons(last))  # no ▶ on the last page


def reply_keyboards(calls):
    """Texts of the bottom (reply) buttons carried by the bot's messages."""
    out = []
    for n, p in calls:
        kb = p.get("reply_markup") or {}
        for row in kb.get("keyboard", []):
            out += [b["text"] for b in row]
    return out


async def test_bottom_buttons_stay_with_the_person(factory, db):
    await services.add_to_box(db, None, ["52660301"], "32")
    h = Harness(factory)
    buttons_ = {"🔍 Поиск", "➕ Добавить", "📦 Коробки"}
    for text in ("/start", "/menu", "/help", "60301", "hello", "🔍 Поиск", "/cancel"):
        assert buttons_ <= set(reply_keyboards(await h.say(OWNER, text))), text
    h.settings.result_style = "image"
    assert buttons_ <= set(reply_keyboards(await h.say(OWNER, "60301")))  # picture carries them too
