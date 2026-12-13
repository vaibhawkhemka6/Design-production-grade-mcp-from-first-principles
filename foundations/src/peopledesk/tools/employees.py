"""Employee directory search, for managers and HR only (role-filtered: other
callers don't even see this tool in `tools/list`)."""

from __future__ import annotations

import base64
from typing import Annotated

from fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from mcp_core.resilience.errors import UserFixable
from mcp_core.server import request_context, roles_tags
from pydantic import BaseModel, Field

from peopledesk import repository as repo
from peopledesk.deps import get_deps


class EmployeeSummary(BaseModel):
    id: str
    name: str
    email: str
    role: str


class EmployeePage(BaseModel):
    employees: list[EmployeeSummary]
    next_cursor: str | None = Field(
        description="Pass back as `cursor` to get the next page; null when there are no more"
    )


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        tags=roles_tags("manager", "hr_admin"),
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    async def search_employees(
        ctx: Context,
        query: Annotated[
            str, Field(min_length=1, max_length=100, description="Part of a name or email")
        ],
        cursor: Annotated[
            str | None, Field(description="next_cursor from the previous page")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> EmployeePage:
        """Search the employee directory by name or email. Results are paged."""
        await request_context(ctx)
        after_id = _decode_cursor(cursor)
        async with get_deps(ctx).db.tx() as conn:
            rows = await repo.search_employees(conn, query, after_id=after_id, limit=limit + 1)
        page, more = rows[:limit], len(rows) > limit
        return EmployeePage(
            employees=[EmployeeSummary(**r) for r in page],
            next_cursor=_encode_cursor(page[-1]["id"]) if more else None,
        )


def _encode_cursor(last_id: str) -> str:
    return base64.urlsafe_b64encode(last_id.encode()).decode()


def _decode_cursor(cursor: str | None) -> str | None:
    if cursor is None:
        return None
    try:
        return base64.urlsafe_b64decode(cursor.encode()).decode()
    except ValueError:
        raise UserFixable("Invalid cursor. Start again without a cursor.") from None
