"""aiohttp session with retries + backoff for transient Telegram errors."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter, TelegramServerError
from aiogram.methods import GetUpdates, TelegramMethod

log = logging.getLogger(__name__)


class RetrySession(AiohttpSession):
    def __init__(self, max_attempts: int = 5, base_delay: float = 1.0, **kw: Any):
        super().__init__(**kw)
        self.max_attempts = max_attempts
        self.base_delay = base_delay

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout: int | None = None) -> Any:
        delay = self.base_delay
        for attempt in range(1, self.max_attempts + 1):
            try:
                return await super().make_request(bot, method, timeout)
            except TelegramRetryAfter as e:
                if attempt == self.max_attempts:
                    raise
                log.warning("Flood control on %s, sleeping %ss", type(method).__name__, e.retry_after)
                await asyncio.sleep(e.retry_after + 0.5)
            except (TelegramNetworkError, TelegramServerError) as e:
                # getUpdates has its own backoff inside aiogram's polling loop
                if isinstance(method, GetUpdates) or attempt == self.max_attempts:
                    raise
                log.warning("Telegram transient error on %s (attempt %d): %s", type(method).__name__, attempt, e)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
        raise RuntimeError("unreachable")  # pragma: no cover
