"""One error taxonomy for the whole repo (first version; M3 extends it).

Tool failures the model can act on are returned as tool results with
`isError: true` and a message that says what to do next. Protocol problems
(malformed requests, unknown methods) stay JSON-RPC errors and are handled by
FastMCP itself.

| Class          | Model sees                                 |
|----------------|--------------------------------------------|
| UserFixable    | what to change, and which tool to call     |
| Retryable      | wait, then retry                           |
| Permanent      | stop, pick something else                  |
"""

from __future__ import annotations

from fastmcp.exceptions import ToolError


class CoreToolError(ToolError):
    kind = "error"

    def __init__(self, message: str) -> None:
        super().__init__(f"[{self.kind}] {message}")


class UserFixable(CoreToolError):
    """The arguments were wrong; the message says how to fix them."""

    kind = "user_fixable"


class Retryable(CoreToolError):
    """A dependency is temporarily unavailable; retrying later may work."""

    kind = "retryable"

    def __init__(self, message: str, *, retry_after_s: float | None = None) -> None:
        if retry_after_s is not None:
            message = f"{message} Retry after {retry_after_s:g}s."
        super().__init__(message)


class Permanent(CoreToolError):
    """Retrying won't help: not allowed, not found, or not possible."""

    kind = "permanent"
