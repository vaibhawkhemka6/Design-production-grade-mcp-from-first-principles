"""Payslip tools. Payslips live in the payroll provider (foundations/mocks), so these
tools reach outside PeopleDesk: `openWorldHint` is set, and every failure of
that call becomes an error the model can act on."""

from __future__ import annotations

from typing import Annotated, Any

from fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from mcp_core.resilience.errors import Permanent
from mcp_core.server import request_context
from pydantic import BaseModel, Field

from peopledesk.deps import get_deps

Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Month as YYYY-MM")]


class LineItem(BaseModel):
    code: str
    label: str
    amount: int


class Payslip(BaseModel):
    employee_id: str
    month: str
    currency: str
    earnings: list[LineItem]
    deductions: list[LineItem]
    gross: int
    total_deductions: int
    net_pay: int


class PayslipExplanation(BaseModel):
    month: str
    explanation: str


def register(mcp: FastMCP) -> None:
    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))
    async def get_payslip(
        ctx: Context,
        month: Month,
        employee_id: Annotated[
            str | None,
            Field(
                description="Leave empty for the calling employee. Only HR admins may "
                "read another employee's payslip."
            ),
        ] = None,
    ) -> Payslip:
        """Get a payslip (earnings, deductions, net pay) for one month."""
        rc = await request_context(ctx)
        target = employee_id or rc.user.id
        # The model is an untrusted caller: it may pass someone else's ID.
        if target != rc.user.id and "hr_admin" not in rc.user.roles:
            raise Permanent(
                "You can only read your own payslip. Tell the user to ask HR for anyone else's."
            )
        data = await get_deps(ctx).payroll.get_payslip(target, month)
        return Payslip(**data)

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True))
    async def explain_payslip(ctx: Context, month: Month) -> PayslipExplanation:
        """Explain the CALLING employee's payslip for a month in plain English:
        what each earning and deduction is, and how gross pay becomes net pay."""
        rc = await request_context(ctx)
        deps = get_deps(ctx)
        data: dict[str, Any] = await deps.payroll.get_payslip(rc.user.id, month)
        return PayslipExplanation(month=month, explanation=await deps.explainer.explain(data))
