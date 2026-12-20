"""Daily backup job: python -m app.backup  (Railway cron service / docker backup service).

1. pg_dump -Fc of the whole database (falls back to a pure-Python CSV export if pg_dump is
   unavailable or its version does not match the server).
2. Sends the file to ADMIN_ID via Telegram sendDocument (Railway has no persistent host disk).
3. Optionally keeps a copy in BACKUP_DIR (docker-compose volume) with 7-day retention.
4. Records the run in the `backups` table and logs the last 7 backups.
Exits when done (required for cron services).
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from aiogram import Bot
from aiogram.types import FSInputFile

from app.config import load_settings
from app.db import create_pool, run_migrations
from app.logging_setup import setup_logging

log = logging.getLogger("backup")
TABLES = ["users", "photos", "likes", "matches", "messages", "blocks", "reports", "shared_contacts", "schema_migrations"]
KEEP = int(os.getenv("BACKUP_KEEP", "7"))


def pg_dump(dsn: str, out: Path) -> bool:
    if not shutil.which("pg_dump"):
        return False
    r = subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--no-privileges", f"--file={out}", dsn],
                       capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        log.warning("pg_dump failed (%s), using CSV fallback", r.stderr.strip()[:500])
        return False
    return True


async def csv_dump(pool, out: Path) -> None:
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        async with pool.acquire() as conn:
            for t in TABLES:
                buf = io.BytesIO()
                await conn.copy_from_query(f"SELECT * FROM {t}", output=buf, format="csv", header=True)
                z.writestr(f"{t}.csv", buf.getvalue())
        for f in sorted((Path(__file__).resolve().parent.parent / "migrations").glob("*.sql")):
            z.write(f, f"schema/{f.name}")


async def run() -> int:
    settings = load_settings()
    setup_logging(settings.log_dir, settings.log_level, "backup")
    pool = await create_pool(settings.database_url, attempts=10)
    await run_migrations(pool)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M")
    tmp = Path(tempfile.mkdtemp())
    out = tmp / f"dating_{ts}.dump"
    method = "pg_dump"
    try:
        if not await asyncio.to_thread(pg_dump, settings.database_url, out):
            out = tmp / f"dating_{ts}.csv.zip"
            method = "csv"
            await csv_dump(pool, out)
        size = out.stat().st_size
        log.info("Backup created: %s (%d bytes, %s)", out.name, size, method)
        file_id = None
        if settings.admin_id and settings.bot_token:
            bot = Bot(settings.bot_token)
            try:
                stats = await pool.fetchrow("SELECT (SELECT count(*) FROM users) u, (SELECT count(*) FROM matches) m, (SELECT count(*) FROM messages) msg")
                msg = await bot.send_document(
                    settings.admin_id, FSInputFile(out),
                    caption=f"💾 Резервная копия {ts} UTC\n{method}, {size / 1024:.1f} KB\n"
                            f"Пользователей: {stats['u']}, совпадений: {stats['m']}, сообщений: {stats['msg']}",
                )
                file_id = msg.document.file_id if msg.document else None
            finally:
                await bot.session.close()
        else:
            log.warning("ADMIN_ID/BOT_TOKEN not set: backup not sent to Telegram")
        bdir = os.getenv("BACKUP_DIR")
        if bdir and Path(bdir).is_dir():
            shutil.copy2(out, Path(bdir) / out.name)
            cutoff = time.time() - KEEP * 86400
            for f in Path(bdir).glob("dating_*"):
                if f.stat().st_mtime < cutoff:
                    f.unlink()
                    log.info("Removed old backup %s", f.name)
        await pool.execute("INSERT INTO backups(filename, size_bytes, method, tg_file_id) VALUES($1,$2,$3,$4)",
                           out.name, size, method, file_id)
        rows = await pool.fetch("SELECT created_at, filename, size_bytes FROM backups WHERE ok ORDER BY id DESC LIMIT $1", KEEP)
        log.info("Last %d backups (kept in admin's Telegram chat):", KEEP)
        for r in rows:
            log.info("  %s  %s  %d bytes", r["created_at"].isoformat(timespec="minutes"), r["filename"], r["size_bytes"])
        return 0
    except Exception as e:  # noqa: BLE001
        log.exception("Backup failed")
        await pool.execute("INSERT INTO backups(filename, size_bytes, method, ok, error) VALUES($1,0,$2,FALSE,$3)",
                           out.name, method, str(e)[:500])
        if settings.admin_id and settings.bot_token:
            from app.monitor import notify
            notify(settings, f"❌ Ошибка резервного копирования: {e}")
        return 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        await pool.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
