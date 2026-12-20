"""Step-by-step registration in the chat. Every answer is written to the DB immediately.

The same steps are reused for editing a single field from Settings (FSM data `edit=True`).
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message
from pathlib import Path

from app.callbacks import AdultCb, GenderCb, InterestCb, LangCb, LookCb
from app.cards import send_card
from app.keyboards import REMOVE, adult_kb, gender_kb, interests_kb, lang_kb, looking_kb, main_menu, reply_one
from app.repo import Repo
from app.states import Reg
from app.texts import INTERESTS, Tr, all_variants

log = logging.getLogger(__name__)
router = Router(name="registration")
_photo_locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

WELCOME_IMG = Path(__file__).resolve().parent.parent / "assets" / "welcome.jpg"
ORDER = ["lang", "adult", "name", "age", "gender", "looking", "city", "photos", "bio", "interests"]


async def ask(step: str, bot: Bot, chat_id: int, t: Tr, state: FSMContext, repo: Repo, tg_name: str | None = None) -> None:
    await state.set_state(getattr(Reg, step))
    u = await repo.get_user(chat_id)
    if step == "lang":
        await bot.send_message(chat_id, t("choose_lang"), reply_markup=lang_kb())
    elif step == "adult":
        await bot.send_message(chat_id, t("age_confirm"), reply_markup=adult_kb(t))
    elif step == "name":
        suggestion = (u and u["name"]) or tg_name
        kb = reply_one(suggestion[:30]) if suggestion and 2 <= len(suggestion) <= 30 else REMOVE
        await bot.send_message(chat_id, t("ask_name"), reply_markup=kb)
    elif step == "age":
        kb = reply_one(str(u["age"])) if u and u["age"] else REMOVE
        await bot.send_message(chat_id, t("ask_age"), reply_markup=kb)
    elif step == "gender":
        await bot.send_message(chat_id, t("ask_gender"), reply_markup=gender_kb(t))
    elif step == "looking":
        await bot.send_message(chat_id, t("ask_looking"), reply_markup=looking_kb(t))
    elif step == "city":
        kb = reply_one(u["city"]) if u and u["city"] else REMOVE
        await bot.send_message(chat_id, t("ask_city"), reply_markup=kb)
    elif step == "photos":
        await state.update_data(photos=[])
        has = bool(await repo.get_photos(chat_id))
        await bot.send_message(chat_id, t("ask_photos"), reply_markup=reply_one(t("btn_keep")) if has else REMOVE)
    elif step == "bio":
        kb = reply_one(t("btn_keep")) if u and u["bio"] else reply_one(t("btn_skip"))
        await bot.send_message(chat_id, t("ask_bio"), reply_markup=kb)
    elif step == "interests":
        selected = list(u["interests"]) if u and u["interests"] else []
        await state.update_data(interests=selected)
        await bot.send_message(chat_id, t("ask_interests"), reply_markup=interests_kb(t, selected))


async def show_own_profile(bot: Bot, chat_id: int, t: Tr, repo: Repo) -> None:
    u = await repo.get_user(chat_id)
    await send_card(bot, chat_id, u, await repo.get_photos(chat_id), t, "me")


async def advance(step: str, bot: Bot, chat_id: int, t: Tr, state: FSMContext, repo: Repo, tg_name: str | None = None) -> None:
    data = await state.get_data()
    if data.get("edit"):
        await state.clear()
        await bot.send_message(chat_id, t("saved"), reply_markup=main_menu(t))
        await show_own_profile(bot, chat_id, t, repo)
        return
    if step == "interests":
        await repo.update_user(chat_id, is_registered=True)
        await state.clear()
        await bot.send_message(chat_id, t("reg_done"), reply_markup=main_menu(t))
        await show_own_profile(bot, chat_id, t, repo)
        log.info("User %s completed registration", chat_id)
        return
    await ask(ORDER[ORDER.index(step) + 1], bot, chat_id, t, state, repo, tg_name)


# ---------------- /start ----------------
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, user, t: Tr, repo: Repo, bot: Bot) -> None:
    await state.clear()
    if user and user["is_registered"]:
        await message.answer(t("menu"), reply_markup=main_menu(t))
        return
    await send_welcome(bot, message.chat.id, t, repo)
    await ask("lang", bot, message.chat.id, t, state, repo)


async def send_welcome(bot: Bot, chat_id: int, t: Tr, repo: Repo) -> None:
    """Welcome picture + warm caption. The uploaded file_id is cached in the DB (upload only once)."""
    caption = t("welcome")
    cached = await repo.cache_get("welcome_file_id")
    if cached:
        try:
            await bot.send_photo(chat_id, cached, caption=caption)
            return
        except TelegramBadRequest as e:
            log.warning("Cached welcome file_id rejected (%s), re-uploading", e)
    if not WELCOME_IMG.exists():
        await bot.send_message(chat_id, caption)
        return
    msg = await bot.send_photo(chat_id, FSInputFile(WELCOME_IMG), caption=caption)
    if msg.photo:
        await repo.cache_set("welcome_file_id", msg.photo[-1].file_id)


# ---------------- steps ----------------
@router.callback_query(Reg.lang, LangCb.filter())
async def on_lang(cb: CallbackQuery, callback_data: LangCb, state: FSMContext, repo: Repo, bot: Bot) -> None:
    t = Tr(callback_data.code)
    await repo.ensure_user(cb.from_user.id, cb.from_user.username, t.lang)
    await cb.answer()
    with suppress(TelegramBadRequest):
        await cb.message.edit_reply_markup(reply_markup=None)
    await advance("lang", bot, cb.from_user.id, t, state, repo, cb.from_user.first_name)


@router.callback_query(Reg.adult, AdultCb.filter())
async def on_adult(cb: CallbackQuery, callback_data: AdultCb, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    await cb.answer()
    with suppress(TelegramBadRequest):
        await cb.message.edit_reply_markup(reply_markup=None)
    if not callback_data.ok:
        await state.clear()
        await bot.send_message(cb.from_user.id, t("under18"), reply_markup=REMOVE)
        return
    await repo.update_user(cb.from_user.id, adult_ok=True)
    await advance("adult", bot, cb.from_user.id, t, state, repo, cb.from_user.first_name)


@router.message(Reg.name, F.text)
async def on_name(message: Message, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    name = " ".join(message.text.split())
    if not (2 <= len(name) <= 30) or name.startswith("/"):
        await message.answer(t("bad_name"))
        return
    await repo.update_user(message.from_user.id, name=name)
    await advance("name", bot, message.chat.id, t, state, repo)


@router.message(Reg.age, F.text)
async def on_age(message: Message, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    txt = message.text.strip()
    if not txt.isdigit() or not (18 <= int(txt) <= 99):
        await message.answer(t("bad_age"))
        return
    await repo.update_user(message.from_user.id, age=int(txt))
    await advance("age", bot, message.chat.id, t, state, repo)


@router.callback_query(Reg.gender, GenderCb.filter(F.v.in_({"m", "f"})))
async def on_gender(cb: CallbackQuery, callback_data: GenderCb, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    await cb.answer()
    with suppress(TelegramBadRequest):
        await cb.message.edit_text(f"{t('ask_gender')} {t('btn_male' if callback_data.v == 'm' else 'btn_female')}")
    await repo.update_user(cb.from_user.id, gender=callback_data.v)
    await advance("gender", bot, cb.from_user.id, t, state, repo)


@router.callback_query(Reg.looking, LookCb.filter(F.v.in_({"m", "f", "any"})))
async def on_looking(cb: CallbackQuery, callback_data: LookCb, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    await cb.answer()
    with suppress(TelegramBadRequest):
        await cb.message.edit_text(f"{t('ask_looking')} {t('btn_look_' + callback_data.v)}")
    await repo.update_user(cb.from_user.id, looking_for=callback_data.v)
    await advance("looking", bot, cb.from_user.id, t, state, repo)


@router.message(Reg.city, F.text)
async def on_city(message: Message, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    city = " ".join(message.text.split())
    if not (2 <= len(city) <= 50) or city.startswith("/"):
        await message.answer(t("bad_city"))
        return
    await repo.update_user(message.from_user.id, city=city)
    await advance("city", bot, message.chat.id, t, state, repo)


@router.message(Reg.photos, F.photo)
async def on_photo(message: Message, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    uid = message.from_user.id
    async with _photo_locks[uid]:   # albums arrive as several concurrent updates
        if await state.get_state() != Reg.photos.state:
            return
        photos = list((await state.get_data()).get("photos", []))
        if len(photos) >= 3:
            await message.answer(t("photo_limit"))
            return
        photos.append(message.photo[-1].file_id)
        await state.update_data(photos=photos)
        if len(photos) < 3:
            await message.answer(t("photo_saved", n=len(photos)), reply_markup=reply_one(t("btn_done")))
            return
        await repo.set_photos(uid, photos)
        await advance("photos", bot, message.chat.id, t, state, repo)


@router.message(Reg.photos, F.text)
async def on_photo_text(message: Message, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    uid = message.from_user.id
    photos = (await state.get_data()).get("photos", [])
    if message.text in all_variants("btn_done"):
        if not photos:
            await message.answer(t("need_one_photo"))
            return
        await repo.set_photos(uid, photos)
        await advance("photos", bot, message.chat.id, t, state, repo)
    elif message.text in all_variants("btn_keep") and await repo.get_photos(uid):
        await advance("photos", bot, message.chat.id, t, state, repo)
    else:
        await message.answer(t("need_photo"))


@router.message(Reg.bio, F.text)
async def on_bio(message: Message, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    text = message.text.strip()
    if text in all_variants("btn_keep"):
        pass
    elif text in all_variants("btn_skip"):
        await repo.update_user(message.from_user.id, bio="")
    elif len(text) > 500:
        await message.answer(t("bad_bio"))
        return
    else:
        await repo.update_user(message.from_user.id, bio=text)
    await message.answer("👌", reply_markup=REMOVE)
    await advance("bio", bot, message.chat.id, t, state, repo)


@router.callback_query(Reg.interests, InterestCb.filter())
async def on_interest(cb: CallbackQuery, callback_data: InterestCb, state: FSMContext, t: Tr, repo: Repo, bot: Bot) -> None:
    selected = list((await state.get_data()).get("interests", []))
    key = callback_data.key
    if key == "done":
        if not selected:
            await cb.answer(t("need_interest"), show_alert=True)
            return
        await cb.answer()
        await repo.update_user(cb.from_user.id, interests=selected)
        with suppress(TelegramBadRequest):
            await cb.message.edit_reply_markup(reply_markup=None)
        await advance("interests", bot, cb.from_user.id, t, state, repo)
        return
    if key not in INTERESTS:
        await cb.answer()
        return
    selected.remove(key) if key in selected else selected.append(key)
    await state.update_data(interests=selected)
    await cb.answer()
    with suppress(TelegramBadRequest):
        await cb.message.edit_reply_markup(reply_markup=interests_kb(t, selected))


@router.message(Reg.photos)
async def photos_other(message: Message, t: Tr) -> None:
    await message.answer(t("need_photo"))


@router.message(Reg.lang)
async def lang_other(message: Message, t: Tr) -> None:
    await message.answer(t("choose_lang"), reply_markup=lang_kb())


@router.message(StateFilter(Reg.adult, Reg.name, Reg.age, Reg.gender, Reg.looking, Reg.city, Reg.bio, Reg.interests))
async def reg_other(message: Message, t: Tr) -> None:
    await message.answer(t("answer_above"))
