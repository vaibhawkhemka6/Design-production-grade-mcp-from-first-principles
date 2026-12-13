"""Client for the payroll provider (a separate system PeopleDesk doesn't own).

Every call has a connect timeout (1s) and a read timeout (5s): a call can be
dropped, delayed or fail, and the tool must turn each case into an error the
model can act on.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from mcp_core.resilience.errors import Permanent, Retryable, UserFixable

DEFAULT_TIMEOUT = httpx.Timeout(5.0, connect=1.0)


class PayrollClient:
    def __init__(self, http: httpx.AsyncClient, *, total_timeout_s: float = 6.0) -> None:
        self._http = http
        # Upper bound for the whole call, on top of httpx's connect/read timeouts.
        self._total_timeout_s = total_timeout_s

    @classmethod
    def from_url(cls, base_url: str) -> PayrollClient:
        return cls(httpx.AsyncClient(base_url=base_url, timeout=DEFAULT_TIMEOUT))

    async def aclose(self) -> None:
        await self._http.aclose()

    async def get_payslip(self, employee_id: str, month: str) -> dict[str, Any]:
        try:
            async with asyncio.timeout(self._total_timeout_s):
                resp = await self._http.get(f"/payslips/{employee_id}/{month}")
        except (httpx.TimeoutException, TimeoutError):
            raise Retryable("The payroll system didn't answer in time.", retry_after_s=5) from None
        except httpx.TransportError:
            raise Retryable("The payroll system is unreachable.", retry_after_s=5) from None
        if resp.status_code == 404:
            raise UserFixable(
                f"No payslip for {month}. Payslips exist up to last month; "
                "ask for an earlier month."
            )
        if resp.status_code == 503:
            retry_after = float(resp.headers.get("Retry-After", "5"))
            raise Retryable("The payroll system is busy.", retry_after_s=retry_after)
        if resp.status_code >= 400:
            raise Permanent("The payroll system rejected the request.")
        data: dict[str, Any] = resp.json()
        return data
