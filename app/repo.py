"""All database access lives here (plain SQL over asyncpg)."""
from __future__ import annotations

import asyncio
import functools
import logging
from typing import Any

import asyncpg

from app.db import TRANSIENT_ERRORS

log = logging.getLogger(__name__)

EDITABLE_FIELDS = {
    "username", "lang", "adult_ok", "name", "age", "gender", "looking_for",
    "city", "bio", "interests", "is_active", "is_registered", "is_banned",
}
SKIP_COOLDOWN = "12 hours"   # a skipped ("next") profile may be shown again after this


def retry_db(fn):
    """Retry a repo call on transient connection errors (DB restart, network blip)."""
    @functools.wraps(fn)
    async def wrapper(*a, **kw):
        delay = 0.5
        for attempt in range(1, 4):
            try:
                return await fn(*a, **kw)
            except TRANSIENT_ERRORS as e:
                if attempt == 3:
                    raise
                log.warning("DB transient error in %s (attempt %d): %s", fn.__name__, attempt, e)
                await asyncio.sleep(delay)
                delay *= 2
    return wrapper


def norm_city(city: str | None) -> str:
    return " ".join((city or "").lower().replace("ё", "е").split())


class Repo:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    # ---------------- users ----------------
    @retry_db
    async def get_user(self, uid: int) -> asyncpg.Record | None:
        return await self.pool.fetchrow("SELECT * FROM users WHERE id=$1", uid)

    @retry_db
    async def ensure_user(self, uid: int, username: str | None, lang: str) -> None:
        await self.pool.execute(
            """INSERT INTO users(id, username, lang) VALUES($1,$2,$3)
               ON CONFLICT (id) DO UPDATE SET lang=EXCLUDED.lang, username=EXCLUDED.username, updated_at=now()""",
            uid, username, lang,
        )

    @retry_db
    async def update_user(self, uid: int, **fields: Any) -> None:
        bad = set(fields) - EDITABLE_FIELDS
        if bad:
            raise ValueError(f"not editable: {bad}")
        if "city" in fields:
            fields["city_norm"] = norm_city(fields["city"])
        cols = list(fields)
        sets = ", ".join(f"{c}=${i + 2}" for i, c in enumerate(cols))
        await self.pool.execute(
            f"UPDATE users SET {sets}, updated_at=now() WHERE id=$1", uid, *[fields[c] for c in cols]
        )

    @retry_db
    async def touch(self, uid: int, username: str | None) -> None:
        await self.pool.execute(
            "UPDATE users SET last_seen=now(), username=$2 WHERE id=$1 AND (username IS DISTINCT FROM $2 OR last_seen < now() - interval '1 minute')",
            uid, username,
        )

    @retry_db
    async def delete_user(self, uid: int) -> None:
        await self.pool.execute("DELETE FROM users WHERE id=$1", uid)

    # ---------------- photos ----------------
    @retry_db
    async def set_photos(self, uid: int, file_ids: list[str]) -> None:
        async with self.pool.acquire() as conn, conn.transaction():
            await conn.execute("DELETE FROM photos WHERE user_id=$1", uid)
            await conn.executemany(
                "INSERT INTO photos(user_id, file_id, position) VALUES($1,$2,$3)",
                [(uid, f, i) for i, f in enumerate(file_ids[:3])],
            )

    @retry_db
    async def get_photos(self, uid: int) -> list[str]:
        rows = await self.pool.fetch("SELECT file_id FROM photos WHERE user_id=$1 ORDER BY position", uid)
        return [r["file_id"] for r in rows]

    # ---------------- search ----------------
    @retry_db
    async def next_candidate(self, uid: int) -> asyncpg.Record | None:
        me = await self.get_user(uid)
        if not me or not me["is_registered"]:
            return None
        return await self.pool.fetchrow(
            f"""
            SELECT u.* FROM users u
            WHERE u.id <> $1
              AND u.is_registered AND u.is_active AND NOT u.is_banned
              AND ($2 = 'any' OR u.gender = $2)
              AND (u.looking_for = 'any' OR u.looking_for = $3)
              AND NOT EXISTS (SELECT 1 FROM likes l WHERE l.from_id=$1 AND l.to_id=u.id
                              AND (l.value <> 0 OR l.created_at > now() - interval '{SKIP_COOLDOWN}'))
              AND NOT EXISTS (SELECT 1 FROM blocks b WHERE (b.blocker_id=$1 AND b.blocked_id=u.id)
                                                       OR (b.blocker_id=u.id AND b.blocked_id=$1))
              AND NOT EXISTS (SELECT 1 FROM matches m WHERE m.user_a=LEAST($1,u.id) AND m.user_b=GREATEST($1,u.id))
            ORDER BY (u.city_norm = $4) DESC,
                     (u.last_seen > now() - interval '7 days') DESC,
                     random()
            LIMIT 1
            """,
            uid, me["looking_for"] or "any", me["gender"], me["city_norm"] or "",
        )

    # ---------------- likes / matches ----------------
    @retry_db
    async def rate(self, from_id: int, to_id: int, value: int) -> tuple[bool, int | None]:
        """Store a rating. Returns (is_new_mutual_match, match_id)."""
        if from_id == to_id:
            raise ValueError("cannot rate yourself")
        async with self.pool.acquire() as conn, conn.transaction():
            await conn.execute(
                """INSERT INTO likes(from_id, to_id, value) VALUES($1,$2,$3)
                   ON CONFLICT (from_id, to_id) DO UPDATE SET value=EXCLUDED.value, created_at=now()""",
                from_id, to_id, value,
            )
            if value != 1:
                return False, None
            back = await conn.fetchval("SELECT 1 FROM likes WHERE from_id=$1 AND to_id=$2 AND value=1", to_id, from_id)
            if not back:
                return False, None
            a, b = sorted((from_id, to_id))
            mid = await conn.fetchval(
                "INSERT INTO matches(user_a, user_b) VALUES($1,$2) ON CONFLICT (user_a,user_b) DO NOTHING RETURNING id", a, b
            )
            if mid is None:
                existing = await conn.fetchval("SELECT id FROM matches WHERE user_a=$1 AND user_b=$2", a, b)
                return False, existing
            return True, mid

    _LIKERS_WHERE = """
        FROM likes l JOIN users u ON u.id = l.from_id
        WHERE l.to_id = $1 AND l.value = 1
          AND u.is_registered AND u.is_active AND NOT u.is_banned
          AND NOT EXISTS (SELECT 1 FROM likes r WHERE r.from_id=$1 AND r.to_id=u.id AND r.value <> 0)
          AND NOT EXISTS (SELECT 1 FROM blocks b WHERE (b.blocker_id=$1 AND b.blocked_id=u.id)
                                                   OR (b.blocker_id=u.id AND b.blocked_id=$1))
          AND NOT EXISTS (SELECT 1 FROM matches m WHERE m.user_a=LEAST($1,u.id) AND m.user_b=GREATEST($1,u.id))
    """

    @retry_db
    async def count_likers(self, uid: int) -> int:
        return await self.pool.fetchval("SELECT count(*) " + self._LIKERS_WHERE, uid)

    @retry_db
    async def next_liker(self, uid: int) -> asyncpg.Record | None:
        return await self.pool.fetchrow("SELECT u.* " + self._LIKERS_WHERE + " ORDER BY l.created_at LIMIT 1", uid)

    @retry_db
    async def list_matches(self, uid: int, limit: int = 50) -> list[asyncpg.Record]:
        return await self.pool.fetch(
            """SELECT m.id AS match_id, u.id AS partner_id, u.name, u.age, u.city, u.username
               FROM matches m JOIN users u ON u.id = CASE WHEN m.user_a=$1 THEN m.user_b ELSE m.user_a END
               WHERE (m.user_a=$1 OR m.user_b=$1) AND NOT u.is_banned
                 AND NOT EXISTS (SELECT 1 FROM blocks b WHERE (b.blocker_id=$1 AND b.blocked_id=u.id)
                                                          OR (b.blocker_id=u.id AND b.blocked_id=$1))
               ORDER BY COALESCE(m.last_message_at, m.created_at) DESC LIMIT $2""",
            uid, limit,
        )

    @retry_db
    async def match_partner(self, match_id: int, uid: int) -> asyncpg.Record | None:
        """Partner user row if uid belongs to this match and nobody blocked anybody."""
        return await self.pool.fetchrow(
            """SELECT u.* FROM matches m JOIN users u ON u.id = CASE WHEN m.user_a=$2 THEN m.user_b ELSE m.user_a END
               WHERE m.id=$1 AND (m.user_a=$2 OR m.user_b=$2) AND NOT u.is_banned
                 AND NOT EXISTS (SELECT 1 FROM blocks b WHERE (b.blocker_id=$2 AND b.blocked_id=u.id)
                                                          OR (b.blocker_id=u.id AND b.blocked_id=$2))""",
            match_id, uid,
        )

    @retry_db
    async def match_between(self, a: int, b: int) -> int | None:
        x, y = sorted((a, b))
        return await self.pool.fetchval("SELECT id FROM matches WHERE user_a=$1 AND user_b=$2", x, y)

    # ---------------- messaging ----------------
    @retry_db
    async def save_message(self, match_id: int, sender_id: int, text: str) -> int:
        async with self.pool.acquire() as conn, conn.transaction():
            mid = await conn.fetchval(
                "INSERT INTO messages(match_id, sender_id, text) VALUES($1,$2,$3) RETURNING id", match_id, sender_id, text
            )
            await conn.execute("UPDATE matches SET last_message_at=now() WHERE id=$1", match_id)
            return mid

    @retry_db
    async def mark_delivered(self, message_id: int) -> None:
        await self.pool.execute("UPDATE messages SET delivered=TRUE WHERE id=$1", message_id)

    @retry_db
    async def get_messages(self, match_id: int) -> list[asyncpg.Record]:
        return await self.pool.fetch("SELECT * FROM messages WHERE match_id=$1 ORDER BY id", match_id)

    @retry_db
    async def record_shared_contact(self, match_id: int, uid: int, username: str) -> None:
        await self.pool.execute(
            """INSERT INTO shared_contacts(match_id, user_id, username) VALUES($1,$2,$3)
               ON CONFLICT (match_id, user_id) DO UPDATE SET username=EXCLUDED.username, created_at=now()""",
            match_id, uid, username,
        )

    # ---------------- safety ----------------
    @retry_db
    async def block(self, blocker: int, blocked: int) -> None:
        await self.pool.execute(
            "INSERT INTO blocks(blocker_id, blocked_id) VALUES($1,$2) ON CONFLICT DO NOTHING", blocker, blocked
        )

    @retry_db
    async def report(self, reporter: int, reported: int, reason: str) -> int:
        """Store a report (+block). Returns number of distinct reporters against `reported`."""
        async with self.pool.acquire() as conn, conn.transaction():
            await conn.execute(
                """INSERT INTO reports(reporter_id, reported_id, reason) VALUES($1,$2,$3)
                   ON CONFLICT (reporter_id, reported_id) DO UPDATE SET reason=EXCLUDED.reason""",
                reporter, reported, reason,
            )
            await conn.execute(
                "INSERT INTO blocks(blocker_id, blocked_id) VALUES($1,$2) ON CONFLICT DO NOTHING", reporter, reported
            )
            return await conn.fetchval("SELECT count(DISTINCT reporter_id) FROM reports WHERE reported_id=$1", reported)

    # ---------------- admin / health ----------------
    @retry_db
    async def stats(self) -> dict[str, int]:
        row = await self.pool.fetchrow(
            """SELECT
                 (SELECT count(*) FROM users) AS users,
                 (SELECT count(*) FROM users WHERE is_registered) AS registered,
                 (SELECT count(*) FROM users WHERE is_registered AND is_active AND NOT is_banned) AS visible,
                 (SELECT count(*) FROM users WHERE last_seen > now() - interval '24 hours') AS active_24h,
                 (SELECT count(*) FROM users WHERE gender='m' AND is_registered) AS men,
                 (SELECT count(*) FROM users WHERE gender='f' AND is_registered) AS women,
                 (SELECT count(*) FROM likes WHERE value=1) AS likes,
                 (SELECT count(*) FROM matches) AS matches,
                 (SELECT count(*) FROM messages) AS messages,
                 (SELECT count(*) FROM reports) AS reports,
                 (SELECT count(*) FROM users WHERE is_banned) AS banned"""
        )
        return dict(row)

    @retry_db
    async def heartbeat(self) -> None:
        await self.pool.execute(
            "INSERT INTO heartbeat(id, ts) VALUES(1, now()) ON CONFLICT (id) DO UPDATE SET ts=now()"
        )

    @retry_db
    async def mark_started(self) -> None:
        await self.pool.execute(
            "INSERT INTO heartbeat(id, ts, started_at) VALUES(1, now(), now()) ON CONFLICT (id) DO UPDATE SET ts=now(), started_at=now()"
        )

    # ---------------- cache (e.g. uploaded file_ids) ----------------
    @retry_db
    async def cache_get(self, key: str) -> str | None:
        return await self.pool.fetchval("SELECT value FROM bot_cache WHERE key=$1", key)

    @retry_db
    async def cache_set(self, key: str, value: str) -> None:
        await self.pool.execute(
            "INSERT INTO bot_cache(key, value) VALUES($1,$2) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_at=now()",
            key, value,
        )

    # ---------------- admin browsing ----------------
    @retry_db
    async def admin_profile_count(self) -> int:
        return await self.pool.fetchval("SELECT count(*) FROM users WHERE is_registered")

    @retry_db
    async def admin_profile_at(self, offset: int) -> asyncpg.Record | None:
        return await self.pool.fetchrow(
            "SELECT * FROM users WHERE is_registered ORDER BY created_at DESC, id DESC OFFSET $1 LIMIT 1", offset
        )
