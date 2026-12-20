"""Rendering and sending profile cards."""
from __future__ import annotations

import html
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError

from app.keyboards import card_kb
from app.texts import Tr, city_flag

log = logging.getLogger(__name__)


def contact_line(u, t: Tr) -> str:
    """Telegram contact of a match: @username, or a clickable profile link if there is no username."""
    username = (u["username"] or "").strip().lstrip("@")
    if username:
        return t("match_contact_username", u=html.escape(username))
    name = html.escape(u["name"] or "")
    return t("match_contact_link", link=f'<a href="tg://user?id={(int(u["id"]) if "id" in u else int(u["partner_id"]))}">{name}</a>')


def card_caption(u, t: Tr, show_contact: bool = False) -> str:
    head = f"<b>{html.escape(u['name'] or '')}, {u['age']}, {html.escape(u['city'] or '')}</b>{city_flag(u['city_norm'])}"
    parts = [head]
    if u["bio"]:
        parts.append(html.escape(u["bio"]))
    if u["interests"]:
        parts.append("🏷 " + ", ".join(t(f"i_{k}") for k in u["interests"]))
    caption = "\n\n".join(parts)[:1024]
    if show_contact:
        caption += "\n\n" + contact_line(u, t)
    return caption


async def send_card(bot: Bot, chat_id: int, u, photos: list[str], t: Tr, ctx: str, mid: int = 0):
    caption = card_caption(u, t, show_contact=(ctx == "m"))
    kb = card_kb(t, ctx, u["id"], 0, len(photos), mid)
    if photos:
        return await bot.send_photo(chat_id, photos[0], caption=caption, reply_markup=kb)
    return await bot.send_message(chat_id, caption, reply_markup=kb)


async def safe_send(bot: Bot, chat_id: int, text: str, **kw) -> bool:
    """Send to a user who may have blocked the bot; never raises for that case."""
    try:
        await bot.send_message(chat_id, text, **kw)
        return True
    except TelegramForbiddenError:
        log.info("User %s blocked the bot", chat_id)
    except TelegramBadRequest as e:
        log.warning("Cannot send to %s: %s", chat_id, e)
    return False
