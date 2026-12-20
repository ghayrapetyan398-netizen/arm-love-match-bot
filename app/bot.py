from __future__ import annotations

from aiogram import Dispatcher

from app.config import Settings
from app.fsm_storage import PgStorage
from app.handlers import admin, browse, common, matches, profile, registration
from app.handlers.common import on_error
from app.middlewares import UserMiddleware
from app.repo import Repo


def build_dispatcher(repo: Repo, settings: Settings) -> Dispatcher:
    dp = Dispatcher(storage=PgStorage(repo.pool))
    dp["repo"] = repo
    dp["settings"] = settings
    dp.update.outer_middleware(UserMiddleware(repo, settings.default_lang))
    # order matters: admin -> registration steps -> main menu -> chat -> fallbacks
    routers = (admin.router, registration.router, browse.router, profile.router, matches.router, common.router)
    for r in routers:   # allow building a fresh Dispatcher (tests / restart simulation)
        r._parent_router = None
    dp.include_routers(*routers)
    dp.errors.register(on_error)
    return dp
