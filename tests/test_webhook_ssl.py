from __future__ import annotations

import pytest
from aiohttp.test_utils import TestClient, TestServer
from aiogram import Bot, Dispatcher

from app.db import normalize_database_url
from app.webhook import (
    create_webhook_app, full_webhook_url, port_from_env, webhook_secret_from_env, webhook_url_from_env,
)
from tests.fake_telegram import FakeSession


def _bot_dp():
    return Bot("123456:TEST", session=FakeSession()), Dispatcher()


async def test_health_endpoints():
    bot, dp = _bot_dp()
    app = create_webhook_app(bot, dp)
    async with TestClient(TestServer(app)) as client:
        for path in ("/", "/healthz"):
            r = await client.get(path)
            assert r.status == 200
            assert await r.text() == "ok"
        r = await client.head("/healthz")
        assert r.status == 200


async def test_webhook_route_and_secret():
    bot, dp = _bot_dp()
    app = create_webhook_app(bot, dp, secret_token="s3cret")
    async with TestClient(TestServer(app)) as client:
        r = await client.post("/webhook", json={"update_id": 1})
        assert r.status == 401  # missing secret header
        r = await client.post("/webhook", json={"update_id": 2},
                              headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"})
        assert r.status == 200
        r = await client.get("/webhook")
        assert r.status == 405


def test_env_helpers(monkeypatch):
    monkeypatch.delenv("WEBHOOK_URL", raising=False)
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    assert webhook_url_from_env() == ""
    assert webhook_secret_from_env() is None
    assert port_from_env() == 10000
    monkeypatch.setenv("WEBHOOK_URL", " https://arm-love-match-bot.onrender.com/ ")
    monkeypatch.setenv("WEBHOOK_SECRET", "abc")
    monkeypatch.setenv("PORT", "12345")
    assert full_webhook_url(webhook_url_from_env()) == "https://arm-love-match-bot.onrender.com/webhook"
    assert webhook_secret_from_env() == "abc"
    assert port_from_env() == 12345


async def test_run_webhook_sets_webhook_and_keeps_it_on_shutdown(monkeypatch):
    import asyncio
    import os
    import signal
    from app import webhook as wh

    calls = []
    bot, dp = _bot_dp()

    async def fake_set_webhook(url, **kw):
        calls.append(("set", url, kw.get("secret_token"), kw.get("drop_pending_updates")))
        return True

    async def fake_delete_webhook(*a, **kw):
        calls.append(("delete",))
        return True

    monkeypatch.setattr(bot, "set_webhook", fake_set_webhook)
    monkeypatch.setattr(bot, "delete_webhook", fake_delete_webhook)
    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    task = asyncio.create_task(wh.run_webhook(bot, dp, "https://x.onrender.com", "sec", port, host="127.0.0.1"))
    await asyncio.sleep(0.5)
    import aiohttp
    async with aiohttp.ClientSession() as s:
        async with s.get(f"http://127.0.0.1:{port}/healthz") as r:
            assert r.status == 200
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(task, 5)
    assert calls == [("set", "https://x.onrender.com/webhook", "sec", False)]


def test_normalize_database_url():
    base = "postgresql://u:p@ep-x.eu-central-1.aws.neon.tech/neondb"
    assert normalize_database_url(base) == base
    assert normalize_database_url(base + "?sslmode=require") == base + "?sslmode=require"
    assert normalize_database_url(base + "?sslmode=require&channel_binding=require") == base + "?sslmode=require"
    assert normalize_database_url(base + "?ssl=require") == base + "?sslmode=require"
    assert normalize_database_url("postgresql://dating:dating@localhost:5432/dating") == \
        "postgresql://dating:dating@localhost:5432/dating"


def test_asyncpg_accepts_normalized_neon_dsn():
    from asyncpg.connect_utils import _parse_connect_dsn_and_args
    dsn = normalize_database_url(
        "postgresql://u:p@ep-x.aws.neon.tech/neondb?sslmode=require&channel_binding=require")
    _, params = _parse_connect_dsn_and_args(
        dsn=dsn, host=None, port=None, user=None, password=None, passfile=None, database=None, ssl=None,
        service=None, servicefile=None, direct_tls=None, server_settings=None, target_session_attrs=None,
        krbsrvname=None, gsslib=None)
    assert params.sslmode.name == "require"
    assert not params.server_settings
