"""Fault toggles shared by every mock downstream.

Set them at runtime so a test or a demo can break a dependency on demand:

    POST /_faults  {"delay_ms": 3000, "fail_rate": 0.5, "drop": false}
    DELETE /_faults                      # back to healthy

- delay_ms:  wait this long before answering.
- fail_rate: share of requests (0-1) answered with 503 + Retry-After.
- drop:      never answer (the caller's read timeout fires), like a dropped reply.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import asdict, dataclass

from starlette.requests import Request
from starlette.responses import JSONResponse, Response


@dataclass
class Faults:
    delay_ms: int = 0
    fail_rate: float = 0.0
    drop: bool = False

    async def apply(self) -> Response | None:
        """Run the configured faults. Returns a response to send instead, or None."""
        if self.drop:
            await asyncio.sleep(3600)
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)
        if self.fail_rate and random.random() < self.fail_rate:
            return JSONResponse(
                {"error": "temporarily unavailable"}, status_code=503, headers={"Retry-After": "2"}
            )
        return None


async def set_faults(request: Request) -> JSONResponse:
    faults: Faults = request.app.state.faults
    body = await request.json() if request.method == "POST" else {}
    fresh = Faults(**{k: v for k, v in body.items() if k in Faults.__dataclass_fields__})
    faults.delay_ms, faults.fail_rate, faults.drop = fresh.delay_ms, fresh.fail_rate, fresh.drop
    return JSONResponse(asdict(faults))
