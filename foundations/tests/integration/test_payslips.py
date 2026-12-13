"""Payslips come from the payroll provider; its failures become actionable errors."""

import pytest
from fastmcp.exceptions import ToolError


async def test_own_payslip(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        result = await client.call_tool("get_payslip", {"month": "2026-10"})
    slip = result.structured_content
    assert slip["employee_id"] == "E001" and slip["gross"] == 150000


async def test_employee_cannot_read_someone_elses(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        with pytest.raises(ToolError, match=r"\[permanent\]"):
            await client.call_tool("get_payslip", {"month": "2026-10", "employee_id": "E004"})


async def test_hr_admin_can_read_anyones(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-meera") as client:
        result = await client.call_tool("get_payslip", {"month": "2026-10", "employee_id": "E004"})
    assert result.structured_content["employee_id"] == "E004"


async def test_provider_outage_is_retryable(connect, payroll_app) -> None:  # type: ignore[no-untyped-def]
    payroll_app.state.faults.fail_rate = 1.0
    async with connect("dev-ravi") as client:
        with pytest.raises(ToolError, match=r"\[retryable\].*Retry after"):
            await client.call_tool("get_payslip", {"month": "2026-10"})


async def test_provider_hang_times_out(connect, payroll_app) -> None:  # type: ignore[no-untyped-def]
    payroll_app.state.faults.drop = True
    async with connect("dev-ravi") as client:
        with pytest.raises(ToolError, match=r"\[retryable\]"):
            await client.call_tool("get_payslip", {"month": "2026-10"})


async def test_unexpected_errors_are_masked(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        with pytest.raises(ToolError) as err:
            await client.call_tool("get_payslip", {"month": "2099-01"})
    assert "Traceback" not in str(err.value)


async def test_explain_payslip(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        result = await client.call_tool("explain_payslip", {"month": "2026-10"})
    assert result.structured_content["explanation"]
