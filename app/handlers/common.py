from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, ErrorEvent, Message

from app.keyboards import main_menu
from app.texts import Tr

log = logging.getLogger(__name__)
router = Router(name="common")


@router.message(Command("help"))
async def cmd_help(message: Message, t: Tr) -> None:
    await message.answer(t("help"))


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, user, t: Tr) -> None:
    if not user or not user["is_registered"]:
        await message.answer(t("need_register"))
        return
    await state.clear()
    await message.answer(t("menu"), reply_markup=main_menu(t))


@router.message()
async def fallback(message: Message, user, t: Tr) -> None:
    if not user or not user["is_registered"]:
        await message.answer(t("need_register"))
    else:
        await message.answer(t("use_menu"), reply_markup=main_menu(t))


@router.callback_query()
async def fallback_cb(cb: CallbackQuery) -> None:
    await cb.answer()


async def on_error(event: ErrorEvent) -> bool:
    log.error("Unhandled error on update %s: %r", getattr(event.update, "update_id", "?"), event.exception,
              exc_info=event.exception)
    upd = event.update
    try:
        if upd.callback_query:
            await upd.callback_query.answer(Tr(None)("error"))
        elif upd.message:
            await upd.message.answer(Tr(None)("error"))
    except Exception:  # noqa: BLE001
        pass
    return True
