"""Middleware every case-study server gets from `build_server`.

Order matters, and is fixed in `build_server`:
1. IdentityMiddleware  - resolve the caller once, build `RequestContext`, fail closed.
2. RoleMiddleware      - hide tools the caller's roles can't use, and refuse calls to them.
3. ToolLogMiddleware   - one JSON log line per tool call.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools import Tool
from mcp.shared.exceptions import MCPError

from mcp_core.context import RequestContext
from mcp_core.resilience.errors import Permanent
from mcp_core.server.identity import DevKeyResolver, IdentityError
from mcp_core.telemetry.logging import log_event

if TYPE_CHECKING:
    from fastmcp import Context

STATE_KEY = "mcp_core.request_context"
ROLE_TAG_PREFIX = "role:"

# Methods that work without an identity: discovery only, so a client can find
# out what the server speaks before it has credentials.
_PUBLIC_METHODS = {"server/discover", "initialize", "notifications/initialized", "ping"}


def roles_tags(*roles: str) -> set[str]:
    """Tags that restrict a tool to callers holding at least one of `roles`."""
    return {f"{ROLE_TAG_PREFIX}{r}" for r in roles}


def required_roles(tool: Tool) -> frozenset[str]:
    return frozenset(t[len(ROLE_TAG_PREFIX) :] for t in tool.tags if t.startswith(ROLE_TAG_PREFIX))


def build_request_context(ctx: Context, resolver: DevKeyResolver) -> RequestContext:
    transport = "stdio" if ctx.transport == "stdio" else "http"
    authorization = get_http_headers(include={"authorization"}).get("authorization")
    user, principal = resolver.resolve(authorization=authorization, transport=transport)
    rc = ctx.request_context
    return RequestContext(
        user=user,
        principal=principal,
        transport=transport,
        protocol_version=getattr(rc, "protocol_version", None) if rc is not None else None,
        trace_id=_trace_id(ctx),
    )


def _trace_id(ctx: Context) -> str | None:
    """Trace id from W3C `traceparent` in the request's `_meta`, if the client sent one."""
    rc = ctx.request_context
    meta: Any = getattr(rc, "meta", None) if rc is not None else None
    if meta is None:
        return None
    traceparent = (
        meta.get("traceparent") if isinstance(meta, dict) else getattr(meta, "traceparent", None)
    )
    if not isinstance(traceparent, str):
        return None
    parts = traceparent.split("-")
    return parts[1] if len(parts) == 4 else None


UNAUTHENTICATED = -32001
"""JSON-RPC error code for a request with no valid identity (CareDesk: HTTP 401)."""


class IdentityMiddleware(Middleware):
    def __init__(self, resolver: DevKeyResolver) -> None:
        self._resolver = resolver

    async def on_request(self, context: MiddlewareContext[Any], call_next: Any) -> Any:
        ctx = context.fastmcp_context
        if context.method in _PUBLIC_METHODS or ctx is None:
            return await call_next(context)
        try:
            request_context = build_request_context(ctx, self._resolver)
        except IdentityError as exc:
            log_event("auth.rejected", logging.WARNING, method=context.method, reason=str(exc))
            if context.method == "tools/call":
                # A tool result the model can read and relay to the user.
                raise ToolError(f"[permanent] {exc}") from None
            # Anything else (tools/list, resources/read, ...) is a protocol-level error.
            raise MCPError(UNAUTHENTICATED, str(exc)) from None
        await ctx.set_state(STATE_KEY, request_context, serializable=False)
        return await call_next(context)


class RoleMiddleware(Middleware):
    async def on_list_tools(
        self, context: MiddlewareContext[Any], call_next: Any
    ) -> Sequence[Tool]:
        tools: Sequence[Tool] = await call_next(context)
        rc = await _current(context)
        if rc is None:
            return []
        return [t for t in tools if _allowed(t, rc)]

    async def on_call_tool(self, context: MiddlewareContext[Any], call_next: Any) -> Any:
        rc = await _current(context)
        ctx = context.fastmcp_context
        if rc is not None and ctx is not None:
            tool = await ctx.fastmcp.get_tool(context.message.name)
            if tool is not None and not _allowed(tool, rc):
                raise Permanent(
                    f"You don't have access to '{tool.name}'. "
                    "Tell the user this action needs a different role."
                )
        return await call_next(context)


class ToolLogMiddleware(Middleware):
    async def on_call_tool(self, context: MiddlewareContext[Any], call_next: Any) -> Any:
        rc = await _current(context)
        start = time.perf_counter()
        status = "ok"
        try:
            result = await call_next(context)
            if getattr(result, "is_error", False):
                status = "tool_error"
            return result
        except ToolError:
            status = "tool_error"
            raise
        except Exception:
            status = "exception"
            raise
        finally:
            log_event(
                "tool.call",
                tool=context.message.name,
                status=status,
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
                user=rc.user.id if rc else None,
                principal=str(rc.principal) if rc else None,
                transport=rc.transport if rc else None,
                trace_id=rc.trace_id if rc else None,
            )


def _allowed(tool: Tool, rc: RequestContext) -> bool:
    needed = required_roles(tool)
    return not needed or rc.user.has_any_role(needed)


async def _current(context: MiddlewareContext[Any]) -> RequestContext | None:
    ctx = context.fastmcp_context
    if ctx is None:
        return None
    value = await ctx.get_state(STATE_KEY)
    return value if isinstance(value, RequestContext) else None
