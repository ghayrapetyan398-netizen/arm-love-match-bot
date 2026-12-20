from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, Update

from app.texts import Tr

log = logging.getLogger(__name__)


class UserMiddleware(BaseMiddleware):
    """Loads the user row, injects `user` and translator `t`, blocks banned users."""

    def __init__(self, repo, default_lang: str = "ru"):
        self.repo = repo
        self.default_lang = default_lang

    async def __call__(self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
                       event: TelegramObject, data: dict[str, Any]) -> Any:
        tg_user = data.get("event_from_user")
        user = None
        if tg_user is not None:
            user = await self.repo.get_user(tg_user.id)
            if user is not None:
                await self.repo.touch(tg_user.id, tg_user.username)
        lang = user["lang"] if user else self.default_lang
        t = Tr(lang)
        data["user"] = user
        data["t"] = t
        if user is not None and user["is_banned"] and isinstance(event, Update):
            msg = event.message or (event.callback_query and event.callback_query.message)
            if event.callback_query:
                try:
                    await event.callback_query.answer(t("banned"), show_alert=True)
                except Exception:  # noqa: BLE001
                    pass
            elif msg is not None:
                await msg.answer(t("banned"))
            return None
        return await handler(event, data)
