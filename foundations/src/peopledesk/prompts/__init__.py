"""Prompts: reusable templates the user picks (for example as a slash command)."""

from __future__ import annotations

from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field


def register(mcp: FastMCP) -> None:
    @mcp.prompt(name="onboarding_checklist", description="Plan a new hire's first week")
    def onboarding_checklist(
        new_hire_name: str,
        start_date: Annotated[str, Field(description="Joining date, YYYY-MM-DD")],
    ) -> str:
        return (
            f"{new_hire_name} joins on {start_date}. Read the employee handbook resource, "
            "then write a first-week checklist with owners (HR, IT, manager). "
            "If I confirm, call start_onboarding with the name and date."
        )

    @mcp.prompt(name="explain_my_payslip", description="Walk me through my payslip")
    def explain_my_payslip(month: Annotated[str, Field(description="YYYY-MM")]) -> str:
        return (
            f"Call explain_payslip for {month}. Then list each deduction with its amount, "
            "and tell me my net pay. Don't guess about other months."
        )
