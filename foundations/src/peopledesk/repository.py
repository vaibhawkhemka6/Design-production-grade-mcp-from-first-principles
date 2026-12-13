"""All of PeopleDesk's SQL, in one place. Every query takes the caller's IDs as
parameters; nothing here trusts a tool argument to say who the caller is."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import DictRow

Conn = AsyncConnection[DictRow]


async def leave_balances(conn: Conn, employee_id: str) -> dict[str, float]:
    rows = await (
        await conn.execute(
            "select leave_type, days from leave_balances"
            " where employee_id = %s order by leave_type",
            (employee_id,),
        )
    ).fetchall()
    return {r["leave_type"]: float(r["days"]) for r in rows}


async def holidays_between(conn: Conn, start: date, end: date) -> list[dict[str, Any]]:
    rows = await (
        await conn.execute(
            "select day, name from holidays where day between %s and %s order by day", (start, end)
        )
    ).fetchall()
    return [{"date": r["day"].isoformat(), "name": r["name"]} for r in rows]


async def lock_balance(conn: Conn, employee_id: str, leave_type: str) -> Decimal | None:
    row = await (
        await conn.execute(
            "select days from leave_balances where employee_id = %s and leave_type = %s for update",
            (employee_id, leave_type),
        )
    ).fetchone()
    return row["days"] if row else None


async def create_leave_request(
    conn: Conn,
    *,
    employee_id: str,
    leave_type: str,
    start: date,
    end: date,
    days: int,
    reason: str | None,
) -> int:
    await conn.execute(
        "update leave_balances set days = days - %s where employee_id = %s and leave_type = %s",
        (days, employee_id, leave_type),
    )
    row = await (
        await conn.execute(
            """insert into leave_requests
                 (employee_id, leave_type, start_date, end_date, days, reason)
           values (%s, %s, %s, %s, %s, %s) returning id""",
            (employee_id, leave_type, start, end, days, reason),
        )
    ).fetchone()
    assert row is not None
    return int(row["id"])


async def employee(conn: Conn, employee_id: str) -> dict[str, Any] | None:
    return await (
        await conn.execute(
            "select id, name, email, role, manager_id from employees where id = %s", (employee_id,)
        )
    ).fetchone()


async def search_employees(
    conn: Conn, query: str, *, after_id: str | None, limit: int
) -> list[dict[str, Any]]:
    return await (
        await conn.execute(
            """select id, name, email, role from employees
           where (name ilike %s or email ilike %s) and (%s::text is null or id > %s)
           order by id limit %s""",
            (f"%{query}%", f"%{query}%", after_id, after_id, limit),
        )
    ).fetchall()


async def create_onboarding(
    conn: Conn, *, run_id: UUID, name: str, start: date, steps_total: int, requested_by: str
) -> None:
    await conn.execute(
        """insert into onboarding_runs (id, new_hire_name, start_date, steps_total, requested_by)
           values (%s, %s, %s, %s, %s)""",
        (run_id, name, start, steps_total, requested_by),
    )


async def update_onboarding(conn: Conn, run_id: UUID, *, steps_done: int, status: str) -> None:
    await conn.execute(
        """update onboarding_runs set steps_done = %s, status = %s, updated_at = now()
           where id = %s""",
        (steps_done, status, run_id),
    )


async def onboarding(conn: Conn, run_id: UUID) -> dict[str, Any] | None:
    return await (
        await conn.execute(
            """select id, new_hire_name, start_date, status, steps_done, steps_total, requested_by,
                  created_at, updated_at
           from onboarding_runs where id = %s""",
            (run_id,),
        )
    ).fetchone()
