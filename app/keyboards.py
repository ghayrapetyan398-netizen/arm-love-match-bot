from __future__ import annotations

from aiogram.types import InlineKeyboardButton as IB
from aiogram.types import InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove

from app.callbacks import (AdultCb, BlockCb, ChatCb, GenderCb, InterestCb, LangCb, LookCb, MatchCb, PhotoCb,
                           RateCb, ReportCb, SetCb, ShareCb)
from app.texts import INTERESTS, LANGS, Tr

REMOVE = ReplyKeyboardRemove()


def main_menu(t: Tr) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=t("menu_browse"))],
            [KeyboardButton(text=t("menu_likes")), KeyboardButton(text=t("menu_matches"))],
            [KeyboardButton(text=t("menu_profile")), KeyboardButton(text=t("menu_settings"))],
        ],
        resize_keyboard=True, is_persistent=True,
    )


def chat_kb(t: Tr) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t("btn_share"))], [KeyboardButton(text=t("btn_leave"))]],
        resize_keyboard=True, is_persistent=True,
    )


def reply_one(*labels: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=x)] for x in labels], resize_keyboard=True, one_time_keyboard=True)


def lang_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[IB(text=v, callback_data=LangCb(code=k).pack())] for k, v in LANGS.items()])


def adult_kb(t: Tr) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [IB(text=t("btn_yes18"), callback_data=AdultCb(ok=True).pack())],
        [IB(text=t("btn_no18"), callback_data=AdultCb(ok=False).pack())],
    ])


def gender_kb(t: Tr) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        IB(text=t("btn_male"), callback_data=GenderCb(v="m").pack()),
        IB(text=t("btn_female"), callback_data=GenderCb(v="f").pack()),
    ]])


def looking_kb(t: Tr) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [IB(text=t("btn_look_m"), callback_data=LookCb(v="m").pack()),
         IB(text=t("btn_look_f"), callback_data=LookCb(v="f").pack())],
        [IB(text=t("btn_look_any"), callback_data=LookCb(v="any").pack())],
    ])


def interests_kb(t: Tr, selected: list[str]) -> InlineKeyboardMarkup:
    rows, row = [], []
    for key in INTERESTS:
        mark = "✅ " if key in selected else ""
        row.append(IB(text=mark + t(f"i_{key}"), callback_data=InterestCb(key=key).pack()))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([IB(text=t("btn_done"), callback_data=InterestCb(key="done").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def card_kb(t: Tr, ctx: str, target: int, idx: int, n: int, mid: int = 0) -> InlineKeyboardMarkup:
    rows: list[list[IB]] = []
    if ctx == "b":
        rows.append([IB(text=t("btn_like"), callback_data=RateCb(ctx="b", action="like", target=target).pack()),
                     IB(text=t("btn_dislike"), callback_data=RateCb(ctx="b", action="dis", target=target).pack())])
        rows.append([IB(text=t("btn_next"), callback_data=RateCb(ctx="b", action="skip", target=target).pack())])
    elif ctx == "l":
        rows.append([IB(text=t("btn_like_back"), callback_data=RateCb(ctx="l", action="like", target=target).pack()),
                     IB(text=t("btn_dislike"), callback_data=RateCb(ctx="l", action="dis", target=target).pack())])
    if n > 1:
        rows.append([
            IB(text="◀️", callback_data=PhotoCb(ctx=ctx, target=target, idx=(idx - 1) % n, mid=mid).pack()),
            IB(text=f"📷 {idx + 1}/{n}", callback_data=PhotoCb(ctx=ctx, target=target, idx=idx, mid=mid).pack()),
            IB(text="▶️", callback_data=PhotoCb(ctx=ctx, target=target, idx=(idx + 1) % n, mid=mid).pack()),
        ])
    if ctx == "m":
        rows.append([IB(text=t("btn_write"), callback_data=ChatCb(mid=mid).pack())])
        rows.append([IB(text=t("btn_share"), callback_data=ShareCb(mid=mid, act="ask").pack())])
        rows.append([IB(text=t("btn_block"), callback_data=BlockCb(target=target).pack()),
                     IB(text=t("btn_report"), callback_data=ReportCb(target=target).pack())])
    elif ctx in ("b", "l"):
        rows.append([IB(text=t("btn_report"), callback_data=ReportCb(target=target).pack())])
    elif ctx == "me":
        rows.append([IB(text=t("btn_edit_photos"), callback_data=SetCb(act="photos").pack()),
                     IB(text=t("btn_edit_bio"), callback_data=SetCb(act="bio").pack())])
        rows.append([IB(text=t("btn_edit_all"), callback_data=SetCb(act="all").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def match_kb(t: Tr, mid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [IB(text=t("btn_write"), callback_data=ChatCb(mid=mid).pack()),
         IB(text=t("btn_view"), callback_data=MatchCb(mid=mid).pack())],
    ])


def reply_btn_kb(t: Tr, mid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[IB(text=t("btn_reply"), callback_data=ChatCb(mid=mid).pack())]])


def matches_list_kb(rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [IB(text=f"💌 {r['name']}, {r['age']}", callback_data=MatchCb(mid=r["match_id"]).pack())] for r in rows
    ])


def share_confirm_kb(t: Tr, mid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        IB(text=t("btn_confirm"), callback_data=ShareCb(mid=mid, act="yes").pack()),
        IB(text=t("btn_cancel"), callback_data=ShareCb(mid=mid, act="no").pack()),
    ]])


def report_kb(t: Tr, target: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [IB(text=t(f"rr_{r}"), callback_data=ReportCb(target=target, reason=r).pack())]
        for r in ("spam", "fake", "abuse", "minor", "other")
    ] + [[IB(text=t("btn_cancel"), callback_data=SetCb(act="noop").pack())]])


def settings_kb(t: Tr, is_active: bool) -> InlineKeyboardMarkup:
    s = lambda key, act: IB(text=t(key), callback_data=SetCb(act=act).pack())  # noqa: E731
    return InlineKeyboardMarkup(inline_keyboard=[
        [s("btn_edit_name", "name"), s("btn_edit_age", "age")],
        [s("btn_edit_city", "city"), s("btn_edit_looking", "looking")],
        [s("btn_edit_photos", "photos"), s("btn_edit_bio", "bio")],
        [s("btn_edit_interests", "interests"), s("btn_lang", "lang")],
        [s("btn_edit_all", "all")],
        [s("btn_pause", "pause") if is_active else s("btn_resume", "resume")],
        [s("btn_delete", "delete")],
    ])


def delete_confirm_kb(t: Tr) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        IB(text=t("btn_delete_yes"), callback_data=SetCb(act="delete_yes").pack()),
        IB(text=t("btn_cancel"), callback_data=SetCb(act="noop").pack()),
    ]])
