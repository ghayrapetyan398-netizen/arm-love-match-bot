from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class LangCb(CallbackData, prefix="lang"):
    code: str


class AdultCb(CallbackData, prefix="adult"):
    ok: bool


class GenderCb(CallbackData, prefix="gen"):
    v: str


class LookCb(CallbackData, prefix="look"):
    v: str


class InterestCb(CallbackData, prefix="int"):
    key: str


class RateCb(CallbackData, prefix="rate"):
    ctx: str      # b = browse, l = likers
    action: str   # like / dis / skip
    target: int


class PhotoCb(CallbackData, prefix="ph"):
    ctx: str      # b, l, m (match), me (own)
    target: int
    idx: int
    mid: int = 0


class MatchCb(CallbackData, prefix="m"):
    mid: int


class ChatCb(CallbackData, prefix="chat"):
    mid: int


class ShareCb(CallbackData, prefix="share"):
    mid: int
    act: str      # ask / yes / no


class ReportCb(CallbackData, prefix="rep"):
    target: int
    reason: str = ""


class BlockCb(CallbackData, prefix="blk"):
    target: int


class SetCb(CallbackData, prefix="set"):
    act: str


class AdmCb(CallbackData, prefix="adm"):
    act: str      # go / ban / unban / ph
    off: int      # offset in the newest-first list of registered profiles
    idx: int = 0  # photo index
