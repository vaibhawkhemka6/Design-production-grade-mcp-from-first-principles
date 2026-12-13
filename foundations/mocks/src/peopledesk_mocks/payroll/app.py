"""Fake payroll provider for PeopleDesk.

    GET /payslips/{employee_id}/{month}   month = YYYY-MM

Payslips are generated deterministically from the employee and month, so tests
and demos always see the same numbers.
"""

from __future__ import annotations

import os
import re

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from peopledesk_mocks.faults import Faults, set_faults

_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

# Monthly gross salary (INR) per employee in the PeopleDesk seed data.
_GROSS = {"E001": 150_000, "E002": 180_000, "E003": 220_000, "E004": 120_000}


def _payslip(employee_id: str, month: str) -> dict[str, object]:
    gross = _GROSS[employee_id]
    basic = round(gross * 0.5)
    hra = round(gross * 0.2)
    special = gross - basic - hra
    pf = round(basic * 0.12)
    tax = round(gross * 0.1)
    professional_tax = 200
    deductions = pf + tax + professional_tax
    return {
        "employee_id": employee_id,
        "month": month,
        "currency": "INR",
        "earnings": [
            {"code": "BASIC", "label": "Basic salary", "amount": basic},
            {"code": "HRA", "label": "House rent allowance", "amount": hra},
            {"code": "SPL", "label": "Special allowance", "amount": special},
        ],
        "deductions": [
            {"code": "PF", "label": "Provident fund (employee 12%)", "amount": pf},
            {"code": "TDS", "label": "Income tax deducted at source", "amount": tax},
            {"code": "PT", "label": "Professional tax", "amount": professional_tax},
        ],
        "gross": gross,
        "total_deductions": deductions,
        "net_pay": gross - deductions,
    }


async def get_payslip(request: Request) -> Response:
    faulted: Response | None = await request.app.state.faults.apply()
    if faulted is not None:
        return faulted
    employee_id = request.path_params["employee_id"]
    month = request.path_params["month"]
    if not _MONTH.match(month):
        return JSONResponse({"error": "month must be YYYY-MM"}, status_code=400)
    if employee_id not in _GROSS or month > "2026-11":
        return JSONResponse({"error": "no payslip"}, status_code=404)
    return JSONResponse(_payslip(employee_id, month))


def create_app() -> Starlette:
    app = Starlette(
        routes=[
            Route("/payslips/{employee_id}/{month}", get_payslip),
            Route("/_faults", set_faults, methods=["POST", "DELETE"]),
            Route("/healthz", lambda r: JSONResponse({"ok": True})),
        ]
    )
    app.state.faults = Faults()
    return app


def main() -> None:
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8100")),
    )
