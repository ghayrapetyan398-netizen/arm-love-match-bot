"""aiogram FSM storage persisted in PostgreSQL, so registration/chat state survives restarts."""
from __future__ import annotations

from typing import Any, Mapping

import asyncpg
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey


def _key(k: StorageKey) -> str:
    return ":".join(str(p) for p in (k.bot_id, k.chat_id, k.user_id, k.thread_id or "", k.business_connection_id or "", k.destiny))


class PgStorage(BaseStorage):
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        value = state.state if isinstance(state, State) else state
        await self.pool.execute(
            """INSERT INTO fsm_storage(key, state) VALUES($1,$2)
               ON CONFLICT (key) DO UPDATE SET state=EXCLUDED.state, updated_at=now()""",
            _key(key), value,
        )

    async def get_state(self, key: StorageKey) -> str | None:
        return await self.pool.fetchval("SELECT state FROM fsm_storage WHERE key=$1", _key(key))

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        await self.pool.execute(
            """INSERT INTO fsm_storage(key, data) VALUES($1,$2)
               ON CONFLICT (key) DO UPDATE SET data=EXCLUDED.data, updated_at=now()""",
            _key(key), dict(data),
        )

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        v = await self.pool.fetchval("SELECT data FROM fsm_storage WHERE key=$1", _key(key))
        return dict(v) if v else {}

    async def close(self) -> None:
        pass
