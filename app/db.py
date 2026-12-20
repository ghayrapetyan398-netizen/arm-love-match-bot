from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

log = logging.getLogger(__name__)
MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"

TRANSIENT_ERRORS = (
    OSError,
    asyncio.TimeoutError,
    asyncpg.exceptions.ConnectionDoesNotExistError,
    asyncpg.exceptions.InterfaceError,
    asyncpg.exceptions.CannotConnectNowError,
    asyncpg.exceptions.TooManyConnectionsError,
    asyncpg.exceptions.AdminShutdownError,
)


# Query params understood by libpq / Neon / Supabase connection strings but not by asyncpg.
_DROP_QUERY_PARAMS = {"channel_binding", "sslrootcert_system"}


def normalize_database_url(dsn: str) -> str:
    """Make external Postgres URLs (Neon, Supabase, ...) work with asyncpg out of the box.

    * ``?ssl=require`` (libpq-style typo / some providers) is rewritten to ``?sslmode=require``.
    * ``channel_binding`` is dropped: asyncpg would otherwise forward it as a server setting.
    * ``sslmode=require`` itself is natively supported by asyncpg >= 0.30.
    """
    if not dsn or "?" not in dsn:
        return dsn
    parts = urlsplit(dsn)
    if not parts.query:
        return dsn
    out: list[tuple[str, str]] = []
    for k, v in parse_qsl(parts.query, keep_blank_values=True):
        kl = k.lower()
        if kl in _DROP_QUERY_PARAMS:
            continue
        if kl == "ssl":
            kl = "sslmode"
            if v.lower() in ("true", "1", "yes"):
                v = "require"
            elif v.lower() in ("false", "0", "no"):
                v = "disable"
        out.append((kl, v))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(out), parts.fragment))


async def _init_conn(conn: asyncpg.Connection) -> None:
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def create_pool(dsn: str, attempts: int = 30, min_size: int = 1, max_size: int = 10) -> asyncpg.Pool:
    """Create a pool, retrying with backoff while PostgreSQL is starting up."""
    delay = 1.0
    last: Exception | None = None
    for i in range(1, attempts + 1):
        try:
            pool = await asyncpg.create_pool(
                normalize_database_url(dsn), min_size=min_size, max_size=max_size, command_timeout=30,
                init=_init_conn, max_inactive_connection_lifetime=300,
            )
            log.info("Connected to PostgreSQL (attempt %d)", i)
            return pool
        except (*TRANSIENT_ERRORS, asyncpg.PostgresError) as e:
            last = e
            log.warning("PostgreSQL not ready (attempt %d/%d): %s", i, attempts, e)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 15)
    raise RuntimeError(f"Could not connect to PostgreSQL: {last}")


async def run_migrations(pool: asyncpg.Pool, directory: Path = MIGRATIONS_DIR) -> list[str]:
    applied_now: list[str] = []
    async with pool.acquire() as conn:
        await conn.execute("SELECT pg_advisory_lock(727274)")
        try:
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
            )
            done = {r["name"] for r in await conn.fetch("SELECT name FROM schema_migrations")}
            for f in sorted(directory.glob("*.sql")):
                if f.name in done:
                    continue
                async with conn.transaction():
                    await conn.execute(f.read_text(encoding="utf-8"))
                    await conn.execute("INSERT INTO schema_migrations(name) VALUES($1)", f.name)
                applied_now.append(f.name)
                log.info("Applied migration %s", f.name)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(727274)")
    return applied_now
