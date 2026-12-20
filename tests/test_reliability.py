import subprocess
import sys
import time
from pathlib import Path

import asyncpg
import pytest
from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import GetMe, SendMessage

from app.db import run_migrations
from app.monitor import AlertState, Thresholds, check_once
from app.repo import retry_db
from app.retry_session import RetrySession
from tests.conftest import make_settings

ROOT = Path(__file__).resolve().parent.parent


async def test_migrations_idempotent(repo):
    assert await run_migrations(repo.pool) == []


async def test_retry_session_retries_transient_errors(monkeypatch):
    calls = {"n": 0}

    async def flaky(self, bot, method, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TelegramNetworkError(method=method, message="conn reset")
        if calls["n"] == 2:
            raise TelegramRetryAfter(method=method, message="flood", retry_after=0)
        return "ok"
    monkeypatch.setattr(AiohttpSession, "make_request", flaky)
    s = RetrySession(base_delay=0.01)
    bot = Bot("123456:TEST", session=s)
    assert await s.make_request(bot, SendMessage(chat_id=1, text="x")) == "ok"
    assert calls["n"] == 3
    await s.close()


async def test_retry_session_gives_up(monkeypatch):
    async def down(self, bot, method, timeout=None):
        raise TelegramNetworkError(method=method, message="down")
    monkeypatch.setattr(AiohttpSession, "make_request", down)
    s = RetrySession(max_attempts=3, base_delay=0.01)
    with pytest.raises(TelegramNetworkError):
        await s.make_request(Bot("123456:TEST", session=s), GetMe())
    await s.close()


async def test_retry_db_decorator():
    n = {"c": 0}

    @retry_db
    async def f():
        n["c"] += 1
        if n["c"] < 3:
            raise asyncpg.exceptions.ConnectionDoesNotExistError("gone")
        return 42
    assert await f() == 42 and n["c"] == 3


async def test_data_persists_across_pool_reconnect(tg, repo):
    await tg.register(1, gender="m", looking="f")
    await tg.register(2, gender="f", looking="m")
    await repo.rate(1, 2, 1)
    from app.db import create_pool
    from app.repo import Repo
    pool2 = await create_pool(make_settings().database_url, attempts=2)
    r2 = Repo(pool2)
    assert (await r2.get_user(1))["is_registered"] and await r2.count_likers(2) == 1
    await pool2.close()


async def test_heartbeat_and_monitor(repo, monkeypatch):
    import app.monitor as mon
    settings = make_settings()
    monkeypatch.setattr(mon, "tg_call", lambda *a, **k: {"ok": True})
    th, st = Thresholds(), AlertState()
    problems, summary = await check_once(settings, th, st, "/")
    assert "bot" in problems                          # no heartbeat yet -> bot down alert
    await repo.heartbeat()
    problems, summary = await check_once(settings, th, st, "/")
    assert "bot" not in problems and "db" not in problems and "CPU" in summary
    await repo.pool.execute("UPDATE heartbeat SET ts = now() - interval '10 minutes'")
    problems, _ = await check_once(settings, th, st, "/")
    assert "bot" in problems
    th.disk = 0.0
    problems, _ = await check_once(settings, th, st, "/")
    assert "disk" in problems


def test_alert_state_cooldown_and_recovery():
    st = AlertState(cooldown=100)
    send, rec = st.diff({"bot": "down"}, 0)
    assert send == ["down"] and rec == []
    send, rec = st.diff({"bot": "down"}, 50)
    assert send == []
    send, rec = st.diff({"bot": "down"}, 150)
    assert send == ["down"]
    send, rec = st.diff({}, 160)
    assert rec == ["bot"]


def test_healthcheck_script(tmp_path):
    hb = tmp_path / "hb"
    env = {"HEARTBEAT_FILE": str(hb), "PATH": "/usr/bin:/bin"}
    assert subprocess.run([sys.executable, str(ROOT / "app/healthcheck.py")], env=env).returncode == 1
    hb.write_text(str(time.time()))
    assert subprocess.run([sys.executable, str(ROOT / "app/healthcheck.py")], env=env).returncode == 0
    hb.write_text(str(time.time() - 600))
    assert subprocess.run([sys.executable, str(ROOT / "app/healthcheck.py")], env=env).returncode == 1


def test_empty_admin_id_is_allowed(monkeypatch):
    from app.config import load_settings
    monkeypatch.setenv("ADMIN_ID", "")
    monkeypatch.setenv("BOT_TOKEN", "1:x")
    assert load_settings(env_file=False).admin_id == 0
