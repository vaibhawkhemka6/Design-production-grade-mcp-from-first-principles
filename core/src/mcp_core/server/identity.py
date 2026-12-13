"""Who is calling? M1 answers this with development API keys.

Hosted (Streamable HTTP): the client sends `Authorization: Bearer <dev key>`.
Local (stdio): the process is started with `MCP_DEV_KEY=<dev key>` in its env,
because one stdio process serves exactly one user.

The key maps to a user in the case study's config file. Unknown or missing keys
fail closed. M2 replaces this resolver with OAuth token validation; the rest of
the server does not change, because it only ever sees `RequestContext`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from mcp_core.context import Principal, UserRef

DEV_KEY_ENV = "MCP_DEV_KEY"


class IdentityError(Exception):
    """No valid identity on the request. Always fails closed."""


@dataclass(frozen=True)
class DevKey:
    user: UserRef
    client: str


class DevKeyResolver:
    def __init__(self, keys: dict[str, DevKey]) -> None:
        self._keys = keys

    @classmethod
    def from_yaml(cls, path: str | Path) -> DevKeyResolver:
        """Load `dev_keys:` entries: {key, user_id, name, roles, client}."""
        data = yaml.safe_load(Path(path).read_text())
        keys: dict[str, DevKey] = {}
        for entry in data.get("dev_keys", []):
            user = UserRef(
                id=str(entry["user_id"]),
                name=str(entry["name"]),
                roles=frozenset(entry.get("roles", [])),
            )
            keys[str(entry["key"])] = DevKey(user=user, client=str(entry.get("client", "unknown")))
        return cls(keys)

    def resolve(self, *, authorization: str | None, transport: str) -> tuple[UserRef, Principal]:
        key = (
            _key_from_header(authorization) if transport == "http" else os.environ.get(DEV_KEY_ENV)
        )
        if not key:
            raise IdentityError(
                "Missing credentials. Send 'Authorization: Bearer <dev key>' over HTTP, "
                f"or set {DEV_KEY_ENV} for stdio."
            )
        found = self._keys.get(key)
        if found is None:
            raise IdentityError("Unknown dev key.")
        return found.user, Principal(user_id=found.user.id, client=found.client)


def _key_from_header(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()
