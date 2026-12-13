"""Leave tools: balances, holidays, and applying for leave.

`apply_leave` shows two MCP ideas:
- Tool annotations: it changes data and is NOT idempotent (calling it twice
  files two requests), so clients should confirm before calling it.
- Client-side input (2026 spec): called without a leave type, it returns an
  `InputRequiredResult` asking the user "Casual, sick or earned?". The client
  asks, then re-issues the same call with the answer and `requestState`.
  Clients still on the previous spec (2025-06-18) get a `[user_fixable]` error
  instead, telling the model to ask in the chat and call again.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Annotated, Literal

import mcp_types as mt
from fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from mcp_core.resilience.errors import UserFixable
from mcp_core.server import request_context
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import BaseModel, Field

from peopledesk import repository as repo
from peopledesk.deps import get_deps
from peopledesk.workdays import working_days

LeaveType = Literal["casual", "sick", "earned"]
LEAVE_TYPES: tuple[LeaveType, ...] = ("casual", "sick", "earned")


class LeaveBalance(BaseModel):
    employee_id: str
    balances: dict[str, float] = Field(description="Days left per leave type")


class Holiday(BaseModel):
    date: date
    name: str


class Holidays(BaseModel):
    year: int
    holidays: list[Holiday]


class LeaveApplied(BaseModel):
    request_id: int
    leave_type: LeaveType
    start_date: date
    end_date: date
    days_counted: int = Field(description="Working days charged; weekends and holidays are free")
    days_skipped: list[date] = Field(description="Dates in the range that were not charged")
    remaining_balance: float
    status: Literal["pending"] = "pending"


def register(mcp: FastMCP) -> None:
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def get_leave_balance(ctx: Context) -> LeaveBalance:
        """Get the CALLING employee's remaining leave days per type (casual, sick, earned).

        Use before apply_leave to check the employee has enough days. Takes no
        arguments: it always answers for the person you are talking to.
        """
        rc = await request_context(ctx)
        async with get_deps(ctx).db.tx() as conn:
            balances = await repo.leave_balances(conn, rc.user.id)
        return LeaveBalance(employee_id=rc.user.id, balances=balances)

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    async def list_holidays(
        ctx: Context,
        year: Annotated[int, Field(ge=2000, le=2100, description="Calendar year, e.g. 2026")],
    ) -> Holidays:
        """List the company's public holidays in a year.

        Holidays are not charged as leave, so check them before telling an employee
        how many leave days a date range will cost.
        """
        await request_context(ctx)
        async with get_deps(ctx).db.tx() as conn:
            rows = await repo.holidays_between(conn, date(year, 1, 1), date(year, 12, 31))
        return Holidays(year=year, holidays=[Holiday(**r) for r in rows])

    @mcp.tool(
        annotations=ToolAnnotations(
            read_only_hint=False,
            idempotent_hint=False,
            destructive_hint=False,
            open_world_hint=False,
        )
    )
    async def apply_leave(
        ctx: Context,
        start_date: Annotated[
            date, Field(description="First day of leave, ISO format (YYYY-MM-DD)")
        ],
        end_date: Annotated[date, Field(description="Last day of leave, inclusive, ISO format")],
        leave_type: Annotated[
            LeaveType | None,
            Field(
                description="casual, sick or earned. Leave empty if the employee didn't say; "
                "the server will ask them."
            ),
        ] = None,
        reason: Annotated[str | None, Field(max_length=500)] = None,
    ) -> LeaveApplied:
        """Apply for leave for the CALLING employee. Creates a pending request for manager approval.

        Weekends and company holidays in the range are not charged. Check
        get_leave_balance and list_holidays first. NOT idempotent: calling it twice
        files two requests, so call it once per request the employee makes.
        """
        rc = await request_context(ctx)
        if end_date < start_date:
            raise UserFixable("end_date is before start_date. Swap them or ask the employee.")
        if (end_date - start_date).days > 60:
            raise UserFixable("Leave longer than 60 days needs HR. Ask the employee to contact HR.")

        if leave_type is None:
            leave_type = _answered_leave_type(ctx)
            if leave_type is None:
                if not _client_supports_input_required(ctx):
                    # Clients on the previous spec (2025-06-18) have no InputRequiredResult.
                    # Hand the question to the model instead; it asks in the chat.
                    raise UserFixable(
                        f"Leave type is missing. Ask the employee which kind of leave for "
                        f"{start_date} to {end_date}: casual, sick or earned. Then call "
                        "apply_leave again with leave_type set."
                    )
                return _ask_for_leave_type(start_date, end_date)  # type: ignore[return-value]

        deps = get_deps(ctx)
        async with deps.db.tx() as conn:
            holidays = [
                date.fromisoformat(h["date"])
                for h in await repo.holidays_between(conn, start_date, end_date)
            ]
            charged = working_days(start_date, end_date, holidays)
            if not charged:
                raise UserFixable(
                    "Every day in that range is a weekend or holiday, so no leave is needed."
                )
            balance = await repo.lock_balance(conn, rc.user.id, leave_type)
            if balance is None or balance < len(charged):
                have = 0 if balance is None else float(balance)
                raise UserFixable(
                    f"Not enough {leave_type} leave: needs {len(charged)} days, has {have:g}. "
                    "Suggest a shorter range or another leave type."
                )
            request_id = await repo.create_leave_request(
                conn,
                employee_id=rc.user.id,
                leave_type=leave_type,
                start=start_date,
                end=end_date,
                days=len(charged),
                reason=reason,
            )
        skipped = [d for d in _all_days(start_date, end_date) if d not in charged]
        return LeaveApplied(
            request_id=request_id,
            leave_type=leave_type,
            start_date=start_date,
            end_date=end_date,
            days_counted=len(charged),
            days_skipped=skipped,
            remaining_balance=float(balance) - len(charged),
        )


def _client_supports_input_required(ctx: Context) -> bool:
    """InputRequiredResult exists only from MCP 2026-07-28 on."""
    rc = ctx.request_context
    return rc is None or rc.protocol_version in MODERN_PROTOCOL_VERSIONS


def _ask_for_leave_type(start: date, end: date) -> mt.InputRequiredResult:
    return mt.InputRequiredResult(
        result_type="input_required",
        input_requests={
            "leave_type": mt.ElicitRequest(
                method="elicitation/create",
                params=mt.ElicitRequestFormParams(
                    message=f"Which kind of leave for {start} to {end}: casual, sick or earned?",
                    requested_schema={
                        "type": "object",
                        "properties": {
                            "value": {
                                "type": "string",
                                "enum": list(LEAVE_TYPES),
                                "title": "Leave type",
                            }
                        },
                        "required": ["value"],
                    },
                ),
            )
        },
        request_state=json.dumps({"asked": "leave_type"}),
    )


def _answered_leave_type(ctx: Context) -> LeaveType | None:
    """The leave type the user picked on the previous round, if this is the re-issued call."""
    responses = ctx.input_responses
    if not responses or "leave_type" not in responses:
        return None
    answer = responses["leave_type"]
    action = getattr(answer, "action", None)
    content = getattr(answer, "content", None) or {}
    if action != "accept":
        raise UserFixable("The employee didn't choose a leave type, so nothing was filed.")
    value = content.get("value") if isinstance(content, dict) else None
    if value not in LEAVE_TYPES:
        raise UserFixable("Leave type must be casual, sick or earned.")
    return value  # type: ignore[no-any-return]


def _all_days(start: date, end: date) -> list[date]:
    from datetime import timedelta

    return [start + timedelta(days=i) for i in range((end - start).days + 1)]
