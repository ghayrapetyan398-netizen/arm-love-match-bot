from __future__ import annotations

import itertools
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import pytest_asyncio
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import CallbackQuery, Chat, Message, PhotoSize, Update, User

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.bot import build_dispatcher  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import create_pool, run_migrations  # noqa: E402
from app.repo import Repo  # noqa: E402
from tests.fake_telegram import BOT_USER, FakeSession  # noqa: E402

TEST_DB = os.getenv("TEST_DATABASE_URL", "postgresql://dating:dating@localhost:5440/dating_test")
ADMIN_ID = 999_000_001


def make_settings() -> Settings:
    return Settings(bot_token="123456:TEST", admin_id=ADMIN_ID, database_url=TEST_DB,
                    heartbeat_file=Path("/tmp/test_bot_heartbeat"))


class TG:
    """Simulates Telegram users talking to the bot through the real Dispatcher."""

    def __init__(self, repo: Repo, settings: Settings):
        self.repo, self.settings = repo, settings
        self.session = FakeSession()
        self.bot = Bot("123456:TEST", session=self.session, default=DefaultBotProperties(parse_mode="HTML"))
        self.dp = build_dispatcher(repo, settings)
        self._upd = itertools.count(1)
        self._msg = itertools.count(1)
        self.usernames: dict[int, str | None] = {}

    def restart(self) -> None:
        """New Dispatcher + storage instance on the same DB (simulates process restart)."""
        self.dp = build_dispatcher(self.repo, self.settings)

    def user(self, uid: int) -> User:
        return User(id=uid, is_bot=False, first_name=f"Real{uid}", last_name="Secret",
                    username=self.usernames.get(uid, f"user_{uid}"), language_code="ru")

    def _msg_obj(self, uid: int, **kw) -> Message:
        return Message(message_id=next(self._msg), date=datetime.now(timezone.utc),
                       chat=Chat(id=uid, type="private"), from_user=self.user(uid), **kw)

    async def feed(self, **kw) -> None:
        await self.dp.feed_update(self.bot, Update(update_id=next(self._upd), **kw))

    async def text(self, uid: int, text: str) -> None:
        await self.feed(message=self._msg_obj(uid, text=text))

    async def photo(self, uid: int, file_id: str) -> None:
        await self.feed(message=self._msg_obj(uid, photo=[
            PhotoSize(file_id=file_id + "_small", file_unique_id=file_id + "s", width=90, height=90),
            PhotoSize(file_id=file_id, file_unique_id=file_id, width=800, height=800)]))

    async def sticker_like(self, uid: int) -> None:
        from aiogram.types import Location
        await self.feed(message=self._msg_obj(uid, location=Location(latitude=40.18, longitude=44.51)))

    async def press(self, uid: int, data: str, photo: bool = False) -> None:
        extra = {"photo": [PhotoSize(file_id="x", file_unique_id="x", width=1, height=1)], "caption": "card"} if photo else {"text": "card"}
        bot_msg = Message(message_id=next(self._msg), date=datetime.now(timezone.utc), chat=Chat(id=uid, type="private"),
                          from_user=BOT_USER, **extra)
        await self.feed(callback_query=CallbackQuery(id=str(next(self._msg)), from_user=self.user(uid),
                                                     chat_instance="ci", data=data, message=bot_msg))

    # --- keyboard helpers ---
    def buttons(self, call) -> list:
        kb = getattr(call, "reply_markup", None)
        if kb is None:
            return []
        rows = getattr(kb, "inline_keyboard", None) or getattr(kb, "keyboard", None) or []
        return [b for row in rows for b in row]

    def button(self, call, label_part: str):
        for b in self.buttons(call):
            if label_part in b.text:
                return b
        raise AssertionError(f"button '{label_part}' not in {[b.text for b in self.buttons(call)]}")

    async def tap(self, uid: int, label_part: str, call=None) -> None:
        """Press an inline button from the last message (or given call) sent to uid."""
        if call is None:
            for c in reversed(self.session.to(uid, "SendMessage", "SendPhoto", "EditMessageReplyMarkup", "EditMessageMedia")):
                if any(label_part in b.text for b in self.buttons(c) if getattr(b, "callback_data", None)):
                    call = c
                    break
        assert call is not None, f"no message with button {label_part} for {uid}"
        is_photo = type(call).__name__ in ("SendPhoto", "EditMessageMedia", "EditMessageCaption")
        await self.press(uid, self.button(call, label_part).callback_data, photo=is_photo)

    async def register(self, uid: int, name="Ани", age=20, gender="f", looking="m", city="Ереван",
                       photos=("p1",), bio="Люблю путешествия, музыку и новые знакомства.",
                       interests=("travel", "music"), lang="ru") -> None:
        from app.texts import Tr
        t = Tr(lang)
        await self.text(uid, "/start")
        await self.tap(uid, {"ru": "Русский", "en": "English", "hy": "Հայերեն"}[lang])
        await self.tap(uid, t("btn_yes18"))
        await self.text(uid, name)
        await self.text(uid, str(age))
        await self.tap(uid, t("btn_male" if gender == "m" else "btn_female"))
        await self.tap(uid, t("btn_look_" + looking))
        await self.text(uid, city)
        for p in photos:
            await self.photo(uid, f"{p}_{uid}")
        if len(photos) < 3:
            await self.text(uid, t("btn_done"))
        await self.text(uid, bio)
        for i in interests:
            await self.tap(uid, t(f"i_{i}"))
        await self.tap(uid, t("btn_done"))


@pytest_asyncio.fixture
async def repo():
    pool = await create_pool(TEST_DB, attempts=3)
    await run_migrations(pool)
    await pool.execute("TRUNCATE users, reports, fsm_storage, heartbeat, bot_cache, backups RESTART IDENTITY CASCADE")
    yield Repo(pool)
    await pool.close()


@pytest_asyncio.fixture
async def tg(repo):
    tg = TG(repo, make_settings())
    yield tg
    await tg.bot.session.close()
