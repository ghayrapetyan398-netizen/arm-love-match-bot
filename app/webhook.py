"""Webhook mode for hosts like Render (free web service).

Enabled when WEBHOOK_URL is set (e.g. https://arm-love-match-bot.onrender.com).
The aiohttp server listens on 0.0.0.0:$PORT (default 10000) and serves:
  GET  /         -> 200 "ok"   (Render health check)
  GET  /healthz  -> 200 "ok"
  POST /webhook  -> Telegram updates (aiogram SimpleRequestHandler)

IMPORTANT: the Telegram webhook is intentionally NOT deleted on shutdown.
Render's free tier spins the instance down after ~15 min idle; Telegram must keep
the webhook so that the next incoming update wakes the service up again.
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

log = logging.getLogger("app.webhook")

WEBHOOK_PATH = "/webhook"


def webhook_url_from_env() -> str:
    return (os.getenv("WEBHOOK_URL") or "").strip()


def webhook_secret_from_env() -> str | None:
    s = (os.getenv("WEBHOOK_SECRET") or "").strip()
    return s or None


def port_from_env() -> int:
    return int(os.getenv("PORT", "10000") or 10000)


def full_webhook_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}{WEBHOOK_PATH}"


async def _ok(_: web.Request) -> web.Response:
    return web.Response(text="ok")


def create_webhook_app(bot: Bot, dp: Dispatcher, secret_token: str | None = None) -> web.Application:
    app = web.Application()
    app.router.add_get("/", _ok)
    app.router.add_get("/healthz", _ok)
    app.router.add_head("/", _ok)
    app.router.add_head("/healthz", _ok)
    SimpleRequestHandler(
        dispatcher=dp, bot=bot, handle_in_background=True, secret_token=secret_token,
    ).register(app, path=WEBHOOK_PATH)
    setup_application(app, dp, bot=bot)
    return app


async def run_webhook(bot: Bot, dp: Dispatcher, base_url: str, secret_token: str | None,
                      port: int, host: str = "0.0.0.0") -> None:
    app = create_webhook_app(bot, dp, secret_token)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    log.info("HTTP server listening on %s:%s", host, port)
    target = full_webhook_url(base_url)
    await bot.set_webhook(
        target,
        secret_token=secret_token,
        drop_pending_updates=False,
        allowed_updates=dp.resolve_used_update_types(),
    )
    log.info("Webhook set to %s (secret_token=%s)", target, "yes" if secret_token else "no")

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # pragma: no cover
            pass
    try:
        await stop.wait()
    finally:
        log.info("Shutting down HTTP server (Telegram webhook is kept)")
        await runner.cleanup()
