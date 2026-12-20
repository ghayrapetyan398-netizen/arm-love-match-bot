"""In-process fake Telegram Bot API (custom aiogram session). Records every call."""
from __future__ import annotations

import itertools
from datetime import datetime, timezone
from typing import Any

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import TelegramMethod
from aiogram.types import Chat, Message, PhotoSize, User

BOT_USER = User(id=42, is_bot=True, first_name="Dating", username="dating_test_bot")


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod] = []
        self.blocked: set[int] = set()
        self._ids = itertools.count(10_000)

    async def close(self) -> None:
        pass

    async def stream_content(self, *a, **kw):  # pragma: no cover
        raise NotImplementedError
        yield b""

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout: int | None = None) -> Any:
        self.calls.append(method)
        name = type(method).__name__
        chat_id = getattr(method, "chat_id", None)
        if chat_id in self.blocked:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
        if name == "GetMe":
            return BOT_USER
        if name in ("SendMessage", "SendPhoto"):
            photo = None
            if name == "SendPhoto":
                photo = [PhotoSize(file_id=str(method.photo), file_unique_id="u", width=1, height=1)]
            return Message(message_id=next(self._ids), date=datetime.now(timezone.utc),
                           chat=Chat(id=int(chat_id), type="private"), from_user=BOT_USER,
                           text=getattr(method, "text", None), caption=getattr(method, "caption", None), photo=photo)
        return True

    # ------------- assertion helpers -------------
    def to(self, chat_id: int, *names: str) -> list[TelegramMethod]:
        return [c for c in self.calls if getattr(c, "chat_id", None) == chat_id and (not names or type(c).__name__ in names)]

    def texts(self, chat_id: int) -> list[str]:
        out = []
        for c in self.to(chat_id, "SendMessage", "SendPhoto", "EditMessageText"):
            out.append(getattr(c, "text", None) or getattr(c, "caption", None) or "")
        return out

    def last(self, chat_id: int, *names: str) -> TelegramMethod:
        calls = self.to(chat_id, *(names or ("SendMessage", "SendPhoto")))
        assert calls, f"no calls to {chat_id}"
        return calls[-1]

    def names(self) -> list[str]:
        return [type(c).__name__ for c in self.calls]

    def clear(self) -> None:
        self.calls.clear()
