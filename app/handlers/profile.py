"""'My profile' and 'Settings': edit fields, pause/resume, delete."""
from __future__ import annotations

from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from app.callbacks import SetCb
from app.handlers.browse import IDLE
from app.handlers.registration import ask, show_own_profile
from app.keyboards import REMOVE, delete_confirm_kb, main_menu, settings_kb
from app.repo import Repo
from app.texts import Tr, all_variants

router = Router(name="profile")
EDIT_STEPS = {"name", "age", "city", "looking", "photos", "bio", "interests", "lang"}


@router.message(IDLE, F.text.in_(all_variants("menu_profile")))
async def menu_profile(message: Message, state: FSMContext, user, t: Tr, repo: Repo, bot: Bot) -> None:
    if not user or not user["is_registered"]:
        await message.answer(t("need_register"))
        return
    await state.clear()
    await message.answer(t("my_profile"), reply_markup=main_menu(t))
    await show_own_profile(bot, message.chat.id, t, repo)


@router.message(IDLE, F.text.in_(all_variants("menu_settings")))
async def menu_settings(message: Message, state: FSMContext, user, t: Tr) -> None:
    if not user or not user["is_registered"]:
        await message.answer(t("need_register"))
        return
    await state.clear()
    await message.answer(t("settings"), reply_markup=settings_kb(t, user["is_active"]))


@router.callback_query(SetCb.filter())
async def on_setting(cb: CallbackQuery, callback_data: SetCb, state: FSMContext, user, t: Tr, repo: Repo, bot: Bot) -> None:
    act = callback_data.act
    uid = cb.from_user.id
    if act == "noop":
        await cb.answer()
        with suppress(TelegramBadRequest):
            await cb.message.edit_text(t("cancelled"))
        return
    if not user or not user["is_registered"]:
        await cb.answer(t("need_register"), show_alert=True)
        return
    await cb.answer()
    if act in EDIT_STEPS:
        await state.clear()
        await state.update_data(edit=True)
        await ask(act, bot, uid, t, state, repo, cb.from_user.first_name)
    elif act == "all":
        await state.clear()
        await state.update_data(edit=False)
        await ask("name", bot, uid, t, state, repo, cb.from_user.first_name)
    elif act in ("pause", "resume"):
        await repo.update_user(uid, is_active=(act == "resume"))
        with suppress(TelegramBadRequest):
            await cb.message.edit_reply_markup(reply_markup=settings_kb(t, act == "resume"))
        await bot.send_message(uid, t("paused" if act == "pause" else "resumed"), reply_markup=main_menu(t))
    elif act == "delete":
        await bot.send_message(uid, t("delete_confirm"), reply_markup=delete_confirm_kb(t))
    elif act == "delete_yes":
        await repo.delete_user(uid)
        await state.clear()
        with suppress(TelegramBadRequest):
            await cb.message.edit_reply_markup(reply_markup=None)
        await bot.send_message(uid, t("deleted"), reply_markup=REMOVE)
