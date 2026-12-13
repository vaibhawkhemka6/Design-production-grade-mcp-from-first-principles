"""The payroll client turns every way the payroll call can fail into an error the
model can act on. Runs against the real mock app, in-process (no Docker)."""

import httpx
import pytest
from mcp_core.resilience.errors import Permanent, Retryable, UserFixable
from peopledesk.payroll import PayrollClient
from peopledesk_mocks.payroll.app import create_app


def _client(app) -> PayrollClient:  # type: ignore[no-untyped-def]
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://payroll")
    return PayrollClient(http, total_timeout_s=0.5)


async def test_returns_payslip() -> None:
    slip = await _client(create_app()).get_payslip("E001", "2026-10")
    assert slip["net_pay"] == slip["gross"] - slip["total_deductions"]


async def test_unknown_month_is_user_fixable() -> None:
    with pytest.raises(UserFixable, match="No payslip"):
        await _client(create_app()).get_payslip("E001", "2030-01")


async def test_503_is_retryable_with_retry_after() -> None:
    app = create_app()
    app.state.faults.fail_rate = 1.0
    with pytest.raises(Retryable, match="Retry after 2s"):
        await _client(app).get_payslip("E001", "2026-10")


async def test_dropped_reply_times_out_as_retryable() -> None:
    app = create_app()
    app.state.faults.drop = True
    with pytest.raises(Retryable, match="didn't answer in time"):
        await _client(app).get_payslip("E001", "2026-10")


async def test_bad_request_is_permanent() -> None:
    with pytest.raises(Permanent):
        await _client(create_app()).get_payslip("E001", "October")
