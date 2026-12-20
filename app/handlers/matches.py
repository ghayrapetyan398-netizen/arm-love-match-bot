"""Matches list, internal chat relay and voluntary username sharing."""
from __future__ import annotations

import html
import logging
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.callbacks import ChatCb, MatchCb, ShareCb
from app.cards import contact_line, safe_send, send_card
from app.handlers.browse import IDLE
from app.keyboards import chat_kb, main_menu, matches_list_kb, reply_btn_kb, share_confirm_kb
from app.repo import Repo
from app.states import ChatSt
from app.texts import Tr, all_variants

log = logging.getLogger(__name__)
router = Router(name="matches")
MAX_LEN = 3000


@router.message(IDLE, F.text.in_(all_variants("menu_matches")))
async def menu_matches(message: Message, state: FSMContext, user, t: Tr, repo: Repo) -> None:
    if not user or not user["is_registered"]:
        await message.answer(t("need_register"))
        return
    await state.clear()
    rows = await repo.list_matches(user["id"])
    if not rows:
        await message.answer(t("no_matches"), reply_markup=main_menu(t))
        return
    lines = [t("matches_list", n=len(rows))]
    for r in rows:
        lines.append(f"• <b>{html.escape(r['name'] or '')}, {r['age']}</b> — " + contact_line(r, t))
    await message.answer("\n".join(lines), reply_markup=matches_list_kb(rows))


@router.callback_query(MatchCb.filter())
async def on_match_view(cb: CallbackQuery, callback_data: MatchCb, user, t: Tr, repo: Repo, bot: Bot) -> None:
    partner = await repo.match_partner(callback_data.mid, cb.from_user.id)
    if partner is None:
        await cb.answer(t("chat_unavailable"), show_alert=True)
        return
    await cb.answer()
    await send_card(bot, cb.from_user.id, partner, await repo.get_photos(partner["id"]), t, "m", callback_data.mid)


@router.callback_query(ChatCb.filter())
async def on_chat_enter(cb: CallbackQuery, callback_data: ChatCb, state: FSMContext, user, t: Tr, repo: Repo, bot: Bot) -> None:
    partner = await repo.match_partner(callback_data.mid, cb.from_user.id)
    if partner is None or not user or not user["is_registered"]:
        await cb.answer(t("chat_unavailable"), show_alert=True)
        return
    await cb.answer()
    await state.set_state(ChatSt.chatting)
    await state.set_data({"mid": callback_data.mid, "partner": partner["id"]})
    await bot.send_message(cb.from_user.id, t("chat_enter", name=html.escape(partner["name"])), reply_markup=chat_kb(t))


@router.message(ChatSt.chatting, F.text.in_(all_variants("btn_leave")))
async def on_chat_leave(message: Message, state: FSMContext, t: Tr) -> None:
    await state.clear()
    await message.answer(t("chat_left"), reply_markup=main_menu(t))


@router.message(ChatSt.chatting, F.text.in_(all_variants("btn_share")))
async def on_chat_share(message: Message, state: FSMContext, user, t: Tr, repo: Repo) -> None:
    await ask_share(message.bot, message.from_user.id, message.from_user.username, (await state.get_data()).get("mid", 0), t, repo)


@router.message(ChatSt.chatting, F.text)
async def on_chat_text(message: Message, state: FSMContext, user, t: Tr, repo: Repo, bot: Bot) -> None:
    mid = (await state.get_data()).get("mid", 0)
    partner = await repo.match_partner(mid, message.from_user.id) if user else None
    if partner is None:
        await state.clear()
        await message.answer(t("chat_unavailable"), reply_markup=main_menu(t))
        return
    text = message.text
    if len(text) > MAX_LEN:
        await message.answer(t("msg_too_long"))
        return
    msg_id = await repo.save_message(mid, user["id"], text)
    pt = Tr(partner["lang"])
    try:
        # the bot re-sends the text itself: no forwarding, sender's account stays hidden
        await bot.send_message(partner["id"], pt("msg_from", name=html.escape(user["name"]), text=html.escape(text)),
                               reply_markup=reply_btn_kb(pt, mid))
        await repo.mark_delivered(msg_id)
    except (TelegramForbiddenError, TelegramBadRequest) as e:
        log.info("Relay %s -> %s failed: %s", user["id"], partner["id"], e)
        await message.answer(t("msg_failed"))


@router.message(ChatSt.chatting)
async def on_chat_other(message: Message, t: Tr) -> None:
    await message.answer(t("chat_text_only"))


async def ask_share(bot: Bot, uid: int, username: str | None, mid: int, t: Tr, repo: Repo) -> None:
    partner = await repo.match_partner(mid, uid)
    if partner is None:
        await bot.send_message(uid, t("chat_unavailable"))
        return
    if not username:
        await bot.send_message(uid, t("no_username"))
        return
    await bot.send_message(uid, t("share_confirm", u=username, name=html.escape(partner["name"])),
                           reply_markup=share_confirm_kb(t, mid))


@router.callback_query(ShareCb.filter())
async def on_share(cb: CallbackQuery, callback_data: ShareCb, user, t: Tr, repo: Repo, bot: Bot) -> None:
    await cb.answer()
    if callback_data.act == "ask":
        await ask_share(bot, cb.from_user.id, cb.from_user.username, callback_data.mid, t, repo)
        return
    if callback_data.act != "yes":
        with suppress(TelegramBadRequest):
            await cb.message.edit_text(t("cancelled"))
        return
    partner = await repo.match_partner(callback_data.mid, cb.from_user.id)
    username = cb.from_user.username
    if partner is None or not user:
        await bot.send_message(cb.from_user.id, t("chat_unavailable"))
        return
    if not username:
        await bot.send_message(cb.from_user.id, t("no_username"))
        return
    await repo.record_shared_contact(callback_data.mid, user["id"], username)
    pt = Tr(partner["lang"])
    ok = await safe_send(bot, partner["id"], pt("share_received", name=html.escape(user["name"]), u=username),
                         reply_markup=reply_btn_kb(pt, callback_data.mid))
    with suppress(TelegramBadRequest):
        await cb.message.edit_text(t("share_done") if ok else t("msg_failed"))
