from __future__ import annotations

import html
from contextlib import suppress
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton as IB, InlineKeyboardMarkup, InputMediaPhoto, Message

from app.callbacks import AdmCb
from app.config import Settings
from app.repo import Repo
from app.texts import Tr

router = Router(name="admin")
TZ = ZoneInfo("Asia/Yerevan")
GENDER = {"m": "👨 парень", "f": "👩 девушка"}
LOOK = {"m": "парней", "f": "девушек", "any": "неважно"}


async def is_admin(message: Message, settings: Settings) -> bool:
    return bool(settings.admin_id) and message.from_user is not None and message.from_user.id == settings.admin_id


async def is_admin_cb(cb: CallbackQuery, settings: Settings) -> bool:
    return bool(settings.admin_id) and cb.from_user.id == settings.admin_id


@router.message(Command("stats"), is_admin)
async def cmd_stats(message: Message, repo: Repo) -> None:
    s = await repo.stats()
    await message.answer(
        "📊 <b>Статистика</b>\n"
        f"Пользователей: {s['users']} (анкет: {s['registered']}, видимых: {s['visible']})\n"
        f"Активны за 24ч: {s['active_24h']}\n"
        f"Парни / девушки: {s['men']} / {s['women']}\n"
        f"Лайков: {s['likes']} · Совпадений: {s['matches']} · Сообщений: {s['messages']}\n"
        f"Жалоб: {s['reports']} · Заблокировано: {s['banned']}\n\n"
        "👀 Просмотреть все анкеты: /profiles"
    )


@router.message(Command("ban", "unban"), is_admin)
async def cmd_ban(message: Message, command: CommandObject, repo: Repo) -> None:
    if not command.args or not command.args.strip().lstrip("-").isdigit():
        await message.answer(f"Использование: /{command.command} <user_id>")
        return
    uid = int(command.args.strip())
    if await repo.get_user(uid) is None:
        await message.answer("Пользователь не найден.")
        return
    await repo.update_user(uid, is_banned=(command.command == "ban"))
    await message.answer(f"Готово: {uid} {'заблокирован' if command.command == 'ban' else 'разблокирован'}.")


# ---------------- /profiles: browse all registered profiles ----------------
def _fmt_dt(dt) -> str:
    return dt.astimezone(TZ).strftime("%d.%m.%Y %H:%M") if dt else "—"


def admin_caption(u, off: int, total: int) -> str:
    t = Tr("ru")
    status = "⛔ забанен" if u["is_banned"] else ("✅ видна" if u["is_active"] else "⏸ скрыта")
    lines = [
        f"<b>#{off + 1} из {total}</b> · {status}",
        f"<b>{html.escape(u['name'] or '—')}, {u['age']}, {html.escape(u['city'] or '—')}</b>",
        f"Пол: {GENDER.get(u['gender'], '—')} · Ищет: {LOOK.get(u['looking_for'], '—')}",
    ]
    if u["bio"]:
        lines.append(f"📝 {html.escape(u['bio'])}")
    if u["interests"]:
        lines.append("🏷 " + ", ".join(t(f"i_{k}") for k in u["interests"]))
    lines.append(f"📅 Регистрация: {_fmt_dt(u['created_at'])} · 👁 Был(а): {_fmt_dt(u['last_seen'])}")
    lines.append(f"👤 {('@' + html.escape(u['username'])) if u['username'] else 'без username'} · ID: <code>{u['id']}</code>")
    return "\n".join(lines)[:1024]


def admin_kb(u, off: int, total: int, idx: int, n: int) -> InlineKeyboardMarkup:
    rows = []
    if n > 1:
        rows.append([IB(text="◀️", callback_data=AdmCb(act="ph", off=off, idx=(idx - 1) % n).pack()),
                     IB(text=f"📷 {idx + 1}/{n}", callback_data=AdmCb(act="ph", off=off, idx=idx).pack()),
                     IB(text="▶️", callback_data=AdmCb(act="ph", off=off, idx=(idx + 1) % n).pack())])
    nav = []
    if off > 0:
        nav.append(IB(text="◀️ Пред", callback_data=AdmCb(act="go", off=off - 1).pack()))
    if off + 1 < total:
        nav.append(IB(text="▶️ Далее", callback_data=AdmCb(act="go", off=off + 1).pack()))
    if nav:
        rows.append(nav)
    rows.append([IB(text="✅ Разбанить", callback_data=AdmCb(act="unban", off=off).pack()) if u["is_banned"]
                 else IB(text="🚫 Забанить", callback_data=AdmCb(act="ban", off=off).pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_admin_card(bot: Bot, chat_id: int, repo: Repo, off: int) -> None:
    total = await repo.admin_profile_count()
    if total == 0:
        await bot.send_message(chat_id, "Анкет пока нет.")
        return
    off = max(0, min(off, total - 1))
    u = await repo.admin_profile_at(off)
    photos = await repo.get_photos(u["id"])
    caption, kb = admin_caption(u, off, total), admin_kb(u, off, total, 0, len(photos))
    if photos:
        await bot.send_photo(chat_id, photos[0], caption=caption, reply_markup=kb)
    else:
        await bot.send_message(chat_id, caption, reply_markup=kb)


@router.message(Command("profiles"), is_admin)
async def cmd_profiles(message: Message, repo: Repo, bot: Bot) -> None:
    total = await repo.admin_profile_count()
    if total == 0:
        await message.answer("Анкет пока нет.")
        return
    await message.answer(f"👥 Всего анкет: <b>{total}</b> (сначала новые)")
    await send_admin_card(bot, message.chat.id, repo, 0)


@router.callback_query(AdmCb.filter(), is_admin_cb)
async def on_admin_cb(cb: CallbackQuery, callback_data: AdmCb, repo: Repo, bot: Bot) -> None:
    act, off = callback_data.act, callback_data.off
    if act == "go":
        await cb.answer()
        await send_admin_card(bot, cb.from_user.id, repo, off)
        return
    total = await repo.admin_profile_count()
    u = await repo.admin_profile_at(off) if total else None
    if u is None:
        await cb.answer("Анкета не найдена", show_alert=True)
        return
    idx = callback_data.idx
    if act in ("ban", "unban"):
        await repo.update_user(u["id"], is_banned=(act == "ban"))
        u = await repo.get_user(u["id"])
        await cb.answer("Забанен" if act == "ban" else "Разбанен")
    else:
        await cb.answer()
    photos = await repo.get_photos(u["id"])
    idx = idx % len(photos) if photos else 0
    caption, kb = admin_caption(u, off, total), admin_kb(u, off, total, idx, len(photos))
    with suppress(TelegramBadRequest):
        if act == "ph" and photos:
            await cb.message.edit_media(InputMediaPhoto(media=photos[idx], caption=caption, parse_mode="HTML"), reply_markup=kb)
        elif cb.message.photo:
            await cb.message.edit_caption(caption=caption, reply_markup=kb)
        else:
            await cb.message.edit_text(caption, reply_markup=kb)


@router.callback_query(AdmCb.filter())
async def on_admin_cb_denied(cb: CallbackQuery) -> None:
    await cb.answer()
