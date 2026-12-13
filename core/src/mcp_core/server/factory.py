"""Build and run a case-study MCP server on FastMCP.

FastMCP already speaks MCP 2026-07-28: `server/discover`, version and
capabilities in `_meta`, `Mcp-Method` / `Mcp-Name` headers, `InputRequiredResult`
round trips and the tasks extension. The core adds what every case study needs
on top: identity, role-filtered tools, JSON logs, masked internal errors, and a
`RequestContext` handed to every tool.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any, Literal

from fastmcp import Context, FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from mcp_core.context import RequestContext
from mcp_core.server.identity import DevKeyResolver, IdentityError
from mcp_core.server.middleware import (
    STATE_KEY,
    IdentityMiddleware,
    RoleMiddleware,
    ToolLogMiddleware,
    build_request_context,
)
from mcp_core.tasks import tasks_extension

Lifespan = Callable[[FastMCP[Any]], AbstractAsyncContextManager[dict[str, Any]]]


class CoreMCP(FastMCP[Any]):
    """A FastMCP server that knows how to resolve the caller."""

    identity: DevKeyResolver


def build_server(
    name: str,
    *,
    identity: DevKeyResolver,
    instructions: str | None = None,
    version: str | None = None,
    lifespan: Lifespan | None = None,
    tasks_url: str | None = None,
) -> CoreMCP:
    server = CoreMCP(
        name=name,
        instructions=instructions,
        version=version,
        lifespan=lifespan,
        # Unexpected exceptions reach the client as a generic error, never a stack trace.
        mask_error_details=True,
    )
    server.identity = identity
    server.add_extension(tasks_extension(tasks_url))
    server.add_middleware(IdentityMiddleware(identity))
    server.add_middleware(RoleMiddleware())
    server.add_middleware(ToolLogMiddleware())

    @server.custom_route("/healthz", methods=["GET"])
    async def healthz(request: Request) -> Response:
        """Liveness for Compose/Kubernetes. Not an MCP endpoint; needs no identity."""
        return JSONResponse({"status": "ok"})

    return server


async def request_context(ctx: Context) -> RequestContext:
    """The caller's `RequestContext`, for use inside a tool, resource or prompt.

    Built by `IdentityMiddleware` for foreground requests. A background task has
    no live request, so it is rebuilt from the headers the task carried over.
    """
    value = await ctx.get_state(STATE_KEY)
    if isinstance(value, RequestContext):
        return value
    server = ctx.fastmcp
    if not isinstance(server, CoreMCP):
        raise RuntimeError("request_context() needs a server built with build_server()")
    try:
        return build_request_context(ctx, server.identity)
    except IdentityError as exc:
        from mcp_core.resilience.errors import Permanent

        raise Permanent(str(exc)) from None


def run(
    server: FastMCP[Any],
    transport: Literal["stdio", "http"] | None = None,
    host: str | None = None,
    port: int | None = None,
) -> None:
    """Run over stdio (local hosts like Claude Desktop) or Streamable HTTP (hosted)."""
    transport = transport or os.environ.get("MCP_TRANSPORT", "stdio")  # type: ignore[assignment]
    if transport == "stdio":
        server.run(transport="stdio", show_banner=False)
        return
    server.run(
        transport="http",
        host=host or os.environ.get("MCP_HOST", "127.0.0.1"),
        port=port or int(os.environ.get("MCP_PORT", "8000")),
        path="/mcp",
        # No session affinity: any replica can serve any request.
        stateless_http=True,
        show_banner=False,
    )


__all__ = ["AsyncIterator", "CoreMCP", "build_server", "request_context", "run"]
