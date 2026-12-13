"""Resources: read-only data the client can load into context. Unlike tools,
the host (not the model) decides when to read them."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastmcp import Context, FastMCP
from mcp_core.server import request_context

from peopledesk import repository as repo
from peopledesk.deps import get_deps

CONTENT = Path(__file__).resolve().parent.parent / "content"


def register(mcp: FastMCP) -> None:
    @mcp.resource("peopledesk://handbook", name="Employee handbook", mime_type="text/markdown")
    def handbook() -> str:
        return (CONTENT / "handbook.md").read_text()

    @mcp.resource("peopledesk://policies/leave", name="Leave policy", mime_type="text/markdown")
    def leave_policy() -> str:
        return (CONTENT / "leave_policy.md").read_text()

    @mcp.resource(
        "peopledesk://holidays/{year}", name="Holiday calendar", mime_type="application/json"
    )
    async def holiday_calendar(year: int, ctx: Context) -> list[dict[str, str]]:
        await request_context(ctx)
        async with get_deps(ctx).db.tx() as conn:
            return await repo.holidays_between(conn, date(year, 1, 1), date(year, 12, 31))
