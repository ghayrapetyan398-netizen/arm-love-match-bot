"""Browsing profiles, likes, 'who liked me', photo paging, reports and blocks."""
from __future__ import annotations

import html
import logging
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InputMediaPhoto, Message

from app.callbacks import BlockCb, PhotoCb, RateCb, ReportCb
from app.cards import card_caption, contact_line, safe_send, send_card
from app.config import Settings
from app.keyboards import card_kb, main_menu, match_kb, report_kb
from app.repo import Repo
from app.states import ChatSt
from app.texts import Tr, all_variants

log = logging.getLogger(__name__)
router = Router(name="browse")
IDLE = StateFilter(None, ChatSt.chatting)   # menu works when idle or inside a chat


async def show_next_candidate(bot: Bot, chat_id: int, t: Tr, repo: Repo) -> bool:
    cand = await repo.next_candidate(chat_id)
    if cand is None:
        await bot.send_message(chat_id, t("no_candidates"), reply_markup=main_menu(t))
        return False
    await send_card(bot, chat_id, cand, await repo.get_photos(cand["id"]), t, "b")
    return True


async def show_next_liker(bot: Bot, chat_id: int, t: Tr, repo: Repo) -> bool:
    u = await repo.next_liker(chat_id)
    if u is None:
        await bot.send_message(chat_id, t("no_likers"), reply_markup=main_menu(t))
        return False
    await send_card(bot, chat_id, u, await repo.get_photos(u["id"]), t, "l")
    return True


async def notify_match(bot: Bot, repo: Repo, a, b, mid: int) -> None:
    # re-read both rows so the shown @username is the latest one
    a = await repo.get_user(a["id"]) or a
    b = await repo.get_user(b["id"]) or b
    for me, other in ((a, b), (b, a)):
        tt = Tr(me["lang"])
        text = tt("match", name=html.escape(other["name"]), age=other["age"]) + "\n\n" + contact_line(other, tt)
        await safe_send(bot, me["id"], text, reply_markup=match_kb(tt, mid))


@router.message(IDLE, F.text.in_(all_variants("menu_browse")))
async def menu_browse(message: Message, state: FSMContext, user, t: Tr, repo: Repo, bot: Bot) -> None:
    if not user or not user["is_registered"]:
        await message.answer(t("need_register"))
        return
    await state.clear()
    if not user["is_active"]:
        await message.answer(t("paused_hint"))
    await show_next_candidate(bot, message.chat.id, t, repo)


@router.message(IDLE, F.text.in_(all_variants("menu_likes")))
async def menu_likes(message: Message, state: FSMContext, user, t: Tr, repo: Repo, bot: Bot) -> None:
    if not user or not user["is_registered"]:
        await message.answer(t("need_register"))
        return
    await state.clear()
    n = await repo.count_likers(user["id"])
    if n == 0:
        await message.answer(t("no_likers"), reply_markup=main_menu(t))
        return
    await message.answer(t("likers_count", n=n), reply_markup=main_menu(t))
    await show_next_liker(bot, message.chat.id, t, repo)


@router.callback_query(RateCb.filter(F.action.in_({"like", "dis", "skip"}) & F.ctx.in_({"b", "l"})))
async def on_rate(cb: CallbackQuery, callback_data: RateCb, user, t: Tr, repo: Repo, bot: Bot) -> None:
    if not user or not user["is_registered"]:
        await cb.answer(t("need_register"), show_alert=True)
        return
    with suppress(TelegramBadRequest):
        await cb.message.edit_reply_markup(reply_markup=None)   # prevents double rating
    target = await repo.get_user(callback_data.target)
    if target is None or not target["is_registered"] or target["id"] == user["id"]:
        await cb.answer(t("gone"))
    else:
        value = {"like": 1, "dis": -1, "skip": 0}[callback_data.action]
        if callback_data.ctx == "l" and value == 0:
            value = -1
        mutual, mid = await repo.rate(user["id"], target["id"], value)
        await cb.answer(t({1: "toast_like", -1: "toast_dislike", 0: "toast_skip"}[value]))
        if value == 1:
            if mutual:
                await notify_match(bot, repo, user, target, mid)
            elif mid is None and target["is_active"] and not target["is_banned"]:
                # anonymous notification: the liker's identity is NOT revealed
                await safe_send(bot, target["id"], Tr(target["lang"])("liked_notify"))
    if callback_data.ctx == "b":
        await show_next_candidate(bot, cb.from_user.id, t, repo)
    else:
        await show_next_liker(bot, cb.from_user.id, t, repo)


@router.callback_query(PhotoCb.filter())
async def on_photo_page(cb: CallbackQuery, callback_data: PhotoCb, t: Tr, repo: Repo) -> None:
    u = await repo.get_user(callback_data.target)
    photos = await repo.get_photos(callback_data.target) if u else []
    if not u or not photos:
        await cb.answer(t("gone"))
        return
    idx = callback_data.idx % len(photos)
    try:
        await cb.message.edit_media(
            InputMediaPhoto(media=photos[idx], caption=card_caption(u, t, show_contact=(callback_data.ctx == "m")), parse_mode="HTML"),
            reply_markup=card_kb(t, callback_data.ctx, u["id"], idx, len(photos), callback_data.mid),
        )
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            raise
    await cb.answer()


@router.callback_query(ReportCb.filter())
async def on_report(cb: CallbackQuery, callback_data: ReportCb, user, t: Tr, repo: Repo, bot: Bot, settings: Settings,
                    state: FSMContext) -> None:
    if not user or callback_data.target == user["id"]:
        await cb.answer()
        return
    if not callback_data.reason:
        await cb.answer()
        await bot.send_message(cb.from_user.id, t("report_reason"), reply_markup=report_kb(t, callback_data.target))
        return
    count = await repo.report(user["id"], callback_data.target, callback_data.reason)
    await cb.answer()
    with suppress(TelegramBadRequest):
        await cb.message.edit_text(t("report_done"))
    await _leave_chat_with(state, callback_data.target, bot, cb.from_user.id, t)
    if settings.admin_id:
        await safe_send(bot, settings.admin_id,
                        f"⚠️ Жалоба: {user['id']} → {callback_data.target} ({callback_data.reason}). Всего жалоб: {count}")
    if count >= settings.auto_ban_reports:
        await repo.update_user(callback_data.target, is_banned=True)
        log.warning("User %s auto-banned after %s reports", callback_data.target, count)
        if settings.admin_id:
            await safe_send(bot, settings.admin_id, f"⛔ Пользователь {callback_data.target} автоматически заблокирован ({count} жалоб). /unban {callback_data.target}")


@router.callback_query(BlockCb.filter())
async def on_block(cb: CallbackQuery, callback_data: BlockCb, user, t: Tr, repo: Repo, bot: Bot, state: FSMContext) -> None:
    if not user or callback_data.target == user["id"]:
        await cb.answer()
        return
    await repo.block(user["id"], callback_data.target)
    await cb.answer(t("blocked_done"))
    with suppress(TelegramBadRequest):
        await cb.message.edit_reply_markup(reply_markup=None)
    await bot.send_message(cb.from_user.id, t("blocked_done"), reply_markup=main_menu(t))
    await _leave_chat_with(state, callback_data.target, bot, cb.from_user.id, t)


async def _leave_chat_with(state: FSMContext, target: int, bot: Bot, chat_id: int, t: Tr) -> None:
    if await state.get_state() == ChatSt.chatting.state and (await state.get_data()).get("partner") == target:
        await state.clear()
