"""Postgres access: one async connection pool, one transaction per unit of work.

    async with db.tx() as conn:
        row = await (await conn.execute("select ...", (arg,))).fetchone()

Rows come back as dicts. M2 adds `tenant_tx(ctx)`, which also sets the RLS
tenant context transaction-locally.

Migrations are plain SQL files in dbmate format (`-- migrate:up` /
`-- migrate:down`), applied in filename order and recorded in `schema_migrations`.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool


class Database:
    def __init__(self, dsn: str, *, min_size: int = 1, max_size: int = 10) -> None:
        self._pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
            dsn,
            min_size=min_size,
            max_size=max_size,
            open=False,
            kwargs={"row_factory": dict_row, "autocommit": False},
        )

    async def open(self) -> None:
        await self._pool.open(wait=True, timeout=30)

    async def close(self) -> None:
        await self._pool.close()

    @asynccontextmanager
    async def tx(self) -> AsyncIterator[AsyncConnection[DictRow]]:
        """A connection inside one transaction: commit on success, roll back on error."""
        async with self._pool.connection() as conn, conn.transaction():
            yield conn

    async def migrate(self, migrations_dir: str | Path) -> list[str]:
        """Apply pending `*.sql` migrations in filename order. Returns the ones applied."""
        migrations = await asyncio.to_thread(_read_migrations, Path(migrations_dir))
        applied: list[str] = []
        async with self.tx() as conn:
            await conn.execute(
                "create table if not exists schema_migrations (version text primary key)"
            )
            # One migrator at a time, even with several replicas starting together.
            await conn.execute("select pg_advisory_xact_lock(727274)")
            done = {
                r["version"]
                for r in await (
                    await conn.execute("select version from schema_migrations")
                ).fetchall()
            }
            for version, sql in migrations:
                if version in done:
                    continue
                await conn.execute(_up_section(sql))
                await conn.execute(
                    "insert into schema_migrations (version) values (%s)", (version,)
                )
                applied.append(version)
        return applied


def _read_migrations(migrations_dir: Path) -> list[tuple[str, str]]:
    return [(path.stem, path.read_text()) for path in sorted(migrations_dir.glob("*.sql"))]


def _up_section(sql: str) -> str:
    up = sql.split("-- migrate:up", 1)[-1]
    return up.split("-- migrate:down", 1)[0].strip()


__all__ = ["Database", "DictRow"]
