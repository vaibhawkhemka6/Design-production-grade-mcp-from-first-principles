"""The one object every tool handler receives: who is asking, through what, and how.

Built once per request by middleware (see `mcp_core.server.middleware`) and passed
explicitly. Never stored in a module-level global, so two concurrent requests can't
see each other's identity.

M1 (PeopleDesk) serves a single company, so there is no tenant here yet. The
`tenant` field arrives with `mcp_core.tenancy` in M2.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class UserRef:
    """The human the request acts for."""

    id: str
    name: str
    roles: frozenset[str] = field(default_factory=frozenset)

    def has_any_role(self, roles: frozenset[str] | set[str]) -> bool:
        return bool(self.roles & set(roles))


@dataclass(frozen=True)
class Principal:
    """Who is acting, and through which client: "Ravi via the Slack bot"."""

    user_id: str
    client: str

    def __str__(self) -> str:
        return f"{self.user_id} via {self.client}"


@dataclass(frozen=True)
class RequestContext:
    user: UserRef
    principal: Principal
    transport: str  # "stdio" | "http"
    protocol_version: str | None = None
    trace_id: str | None = None  # from `_meta.traceparent` when the client sends one
