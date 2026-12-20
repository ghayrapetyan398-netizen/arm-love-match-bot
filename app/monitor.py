"""Standalone monitor (separate container): python -m app.monitor

Every CHECK_INTERVAL seconds it checks:
  * Telegram API reachable and token valid (getMe)
  * bot heartbeat in PostgreSQL is fresh (bot process alive and polling loop running)
  * PostgreSQL reachable
  * CPU / RAM / disk usage below thresholds
and sends a Telegram alert to ADMIN_ID (with cooldown) plus a recovery message when it is fixed.
It uses the Bot API directly, so alerts work even when the bot process itself is down.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

import asyncpg
import psutil

from app.config import load_settings
from app.logging_setup import setup_logging

log = logging.getLogger("monitor")


@dataclass
class Thresholds:
    heartbeat_max_age: int = int(os.getenv("HEARTBEAT_MAX_AGE", "180"))
    cpu: float = float(os.getenv("CPU_ALERT_PERCENT", "90"))
    cpu_checks: int = int(os.getenv("CPU_ALERT_CHECKS", "5"))      # consecutive checks before alerting
    ram: float = float(os.getenv("RAM_ALERT_PERCENT", "90"))
    disk: float = float(os.getenv("DISK_ALERT_PERCENT", "85"))


@dataclass
class AlertState:
    cooldown: int = int(os.getenv("ALERT_COOLDOWN", "1800"))
    active: dict[str, float] = field(default_factory=dict)   # problem key -> last alert time
    cpu_high: int = 0

    def diff(self, problems: dict[str, str], now: float) -> tuple[list[str], list[str]]:
        """Returns (messages_to_send_for_problems, recovered_keys)."""
        send = []
        for k, msg in problems.items():
            last = self.active.get(k)
            if last is None or now - last >= self.cooldown:
                send.append(msg)
                self.active[k] = now
        recovered = [k for k in list(self.active) if k not in problems]
        for k in recovered:
            del self.active[k]
        return send, recovered


def tg_call(token: str, method: str, params: dict | None = None, timeout: int = 15) -> dict:
    data = urllib.parse.urlencode(params or {}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def system_problems(th: Thresholds, st: AlertState, disk_path: str) -> tuple[dict[str, str], str]:
    problems: dict[str, str] = {}
    cpu = psutil.cpu_percent(interval=1)
    ram = psutil.virtual_memory().percent
    disk = psutil.disk_usage(disk_path).percent
    st.cpu_high = st.cpu_high + 1 if cpu >= th.cpu else 0
    if st.cpu_high >= th.cpu_checks:
        problems["cpu"] = f"🔥 Высокая загрузка CPU: {cpu:.0f}% (порог {th.cpu:.0f}%)"
    if ram >= th.ram:
        problems["ram"] = f"🧠 Мало свободной памяти: занято {ram:.0f}% (порог {th.ram:.0f}%)"
    if disk >= th.disk:
        problems["disk"] = f"💾 Мало места на диске: занято {disk:.0f}% (порог {th.disk:.0f}%)"
    return problems, f"CPU {cpu:.0f}% · RAM {ram:.0f}% · Disk {disk:.0f}%"


async def heartbeat_age(dsn: str) -> float | None:
    conn = await asyncpg.connect(dsn, timeout=10)
    try:
        return await conn.fetchval("SELECT EXTRACT(EPOCH FROM now() - ts)::float FROM heartbeat WHERE id=1")
    finally:
        await conn.close()


async def check_once(settings, th: Thresholds, st: AlertState, disk_path: str) -> tuple[dict[str, str], str]:
    problems: dict[str, str] = {}
    try:
        r = await asyncio.to_thread(tg_call, settings.bot_token, "getMe")
        if not r.get("ok"):
            problems["tg"] = f"🚫 Telegram getMe вернул ошибку: {r}"
    except Exception as e:  # noqa: BLE001
        problems["tg"] = f"🌐 Telegram API недоступен: {e}"
    try:
        age = await heartbeat_age(settings.database_url)
        if age is None or age > th.heartbeat_max_age:
            problems["bot"] = f"🔴 Бот не отвечает: последний heartbeat {('нет' if age is None else f'{age:.0f} c назад')}"
    except Exception as e:  # noqa: BLE001
        problems["db"] = f"🗄 База данных недоступна: {e}"
    sys_p, summary = await asyncio.to_thread(system_problems, th, st, disk_path)
    problems.update(sys_p)
    return problems, summary


def notify(settings, text: str) -> None:
    if not settings.admin_id:
        log.warning("ADMIN_ID not set, alert not sent: %s", text)
        return
    try:
        tg_call(settings.bot_token, "sendMessage", {"chat_id": settings.admin_id, "text": text})
    except Exception as e:  # noqa: BLE001
        log.error("Failed to send alert: %s", e)


async def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_dir, settings.log_level, "monitor")
    th, st = Thresholds(), AlertState()
    interval = int(os.getenv("CHECK_INTERVAL", "60"))
    disk_path = os.getenv("DISK_PATH", "/hostfs" if os.path.exists("/hostfs") else "/")
    grace = int(os.getenv("STARTUP_GRACE", "90"))
    log.info("Monitor started: interval=%ss disk=%s", interval, disk_path)
    await asyncio.sleep(grace)  # let the bot start after a reboot
    notify(settings, "🛡 Мониторинг бота запущен.")
    while True:
        try:
            problems, summary = await check_once(settings, th, st, disk_path)
            send, recovered = st.diff(problems, time.time())
            for msg in send:
                log.error("ALERT: %s", msg)
                notify(settings, "⚠️ ALERT\n" + msg)
            if recovered:
                log.info("Recovered: %s", recovered)
                notify(settings, "✅ Восстановлено: " + ", ".join(recovered) + f"\n{summary}")
            log.info("check: %s problems=%s", summary, list(problems) or "none")
        except Exception:  # noqa: BLE001
            log.exception("Monitor iteration failed")
        await asyncio.sleep(interval)


if __name__ == "__main__":
    asyncio.run(main())


async def inprocess_loop(settings, pool) -> None:
    """Lightweight monitor running inside the bot process (used on Railway).

    Checks CPU / RAM / disk and DB connectivity and alerts ADMIN_ID. Liveness of the bot itself
    is covered by the separate `monitor` service (python -m app.monitor) and the platform restart policy.
    """
    th, st = Thresholds(), AlertState()
    interval = int(os.getenv("CHECK_INTERVAL", "60"))
    disk_path = os.getenv("DISK_PATH", "/")
    proc = psutil.Process()
    while True:
        await asyncio.sleep(interval)
        try:
            problems, summary = await asyncio.to_thread(system_problems, th, st, disk_path)
            try:
                await pool.fetchval("SELECT 1")
            except Exception as e:  # noqa: BLE001
                problems["db"] = f"🗄 База данных недоступна: {e}"
            rss_mb = proc.memory_info().rss / 1024 / 1024
            send, recovered = st.diff(problems, time.time())
            for msg in send:
                log.error("ALERT: %s", msg)
                await asyncio.to_thread(notify, settings, "⚠️ ALERT\n" + msg)
            if recovered:
                await asyncio.to_thread(notify, settings, "✅ Восстановлено: " + ", ".join(recovered) + f"\n{summary}")
            log.info("resources: %s · bot RSS %.0f MB · problems=%s", summary, rss_mb, list(problems) or "none")
        except Exception:  # noqa: BLE001
            log.exception("In-process monitor iteration failed")
