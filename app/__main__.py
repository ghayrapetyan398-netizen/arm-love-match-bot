"""Entry point: python -m app"""
from __future__ import annotations

import asyncio
import logging
import os
import time

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand

from app.bot import build_dispatcher
from app.cards import safe_send
from app.config import Settings, load_settings
from app.db import create_pool, run_migrations
from app.logging_setup import setup_logging
from app.repo import Repo
from app.retry_session import RetrySession

log = logging.getLogger("app")


async def heartbeat_loop(repo: Repo, settings: Settings) -> None:
    """Proves liveness: DB row (checked by the monitor) + file (checked by the Docker healthcheck)."""
    while True:
        try:
            await repo.heartbeat()
            settings.heartbeat_file.write_text(str(time.time()))
        except Exception as e:  # noqa: BLE001
            log.error("Heartbeat failed: %s", e)
        await asyncio.sleep(settings.heartbeat_interval)


async def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_dir, settings.log_level, "bot")
    if not settings.bot_token:
        raise SystemExit("BOT_TOKEN is not set (see .env.example)")
    pool = await create_pool(settings.database_url)
    await run_migrations(pool)
    repo = Repo(pool)
    await repo.mark_started()
    st = await repo.stats()
    bk = await pool.fetchval("SELECT count(*) FROM backups WHERE ok")
    log.info("DB state on startup: users=%s registered=%s likes=%s matches=%s messages=%s backups=%s",
             st["users"], st["registered"], st["likes"], st["matches"], st["messages"], bk)
    bot = Bot(settings.bot_token, session=RetrySession(), default=DefaultBotProperties(parse_mode="HTML"))
    dp = build_dispatcher(repo, settings)
    me = await bot.get_me()
    from app.webhook import webhook_url_from_env, webhook_secret_from_env, port_from_env, run_webhook
    webhook_base = webhook_url_from_env()
    log.info("Starting @%s (id=%s) with %s", me.username, me.id,
             "webhook" if webhook_base else "long polling")
    if not webhook_base:
        await bot.delete_webhook(drop_pending_updates=False)
    await bot.set_my_commands([BotCommand(command="start", description="Главное меню / Main menu"),
                               BotCommand(command="help", description="Помощь / Help")])
    if settings.admin_id:
        from aiogram.types import BotCommandScopeChat
        try:
            await bot.set_my_commands([BotCommand(command="start", description="Главное меню"),
                                       BotCommand(command="profiles", description="👀 Все анкеты (админ)"),
                                       BotCommand(command="stats", description="📊 Статистика (админ)")],
                                      scope=BotCommandScopeChat(chat_id=settings.admin_id))
        except Exception as e:  # noqa: BLE001  (admin may not have started the bot yet)
            log.warning("Admin commands not set: %s", e)
    hb = asyncio.create_task(heartbeat_loop(repo, settings))
    mon = None
    if os.getenv("INPROCESS_MONITOR", "1") == "1":
        from app.monitor import inprocess_loop
        mon = asyncio.create_task(inprocess_loop(settings, pool))
    if settings.admin_id:
        await safe_send(bot, settings.admin_id, f"✅ Бот @{me.username} запущен.")
    try:
        if webhook_base:
            await run_webhook(bot, dp, webhook_base, webhook_secret_from_env(), port_from_env())
        else:
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), polling_timeout=30)
    finally:
        hb.cancel()
        if mon:
            mon.cancel()
        await bot.session.close()
        await pool.close()
        log.info("Bot stopped")


if __name__ == "__main__":
    asyncio.run(main())
