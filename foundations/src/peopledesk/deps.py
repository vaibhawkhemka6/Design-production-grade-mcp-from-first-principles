"""What PeopleDesk's tools need at runtime, built once at startup (the lifespan)."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastmcp import Context, FastMCP
from mcp_core.db import Database

from peopledesk.explainer import CannedExplainer, ClaudeExplainer, Explainer
from peopledesk.payroll import PayrollClient

PACKAGE_ROOT = Path(__file__).resolve().parents[2]  # foundations/
MIGRATIONS_DIR = PACKAGE_ROOT / "migrations"
DEV_KEYS_FILE = Path(
    os.environ.get("PEOPLEDESK_DEV_KEYS", PACKAGE_ROOT / "config" / "dev_keys.yaml")
)


@dataclass
class Deps:
    db: Database
    payroll: PayrollClient
    explainer: Explainer
    onboarding_step_seconds: float = 13.0

    async def aclose(self) -> None:
        await self.payroll.aclose()
        await self.db.close()


async def deps_from_env() -> Deps:
    db = Database(
        os.environ.get(
            "PEOPLEDESK_DATABASE_URL",
            "postgresql://peopledesk:peopledesk@localhost:5432/peopledesk",
        )
    )
    await db.open()
    if os.environ.get("PEOPLEDESK_AUTO_MIGRATE", "true") == "true":
        await db.migrate(MIGRATIONS_DIR)
    explainer: Explainer = (
        CannedExplainer()
        if os.environ.get("PEOPLEDESK_LLM", "claude") == "canned"
        else ClaudeExplainer.from_env()
    )
    return Deps(
        db=db,
        payroll=PayrollClient.from_url(os.environ.get("PAYROLL_URL", "http://localhost:8100")),
        explainer=explainer,
        onboarding_step_seconds=float(os.environ.get("PEOPLEDESK_ONBOARDING_STEP_SECONDS", "13")),
    )


DepsFactory = Callable[[], Awaitable[Deps]]


def lifespan_for(factory: DepsFactory) -> Callable[[FastMCP[Any]], Any]:
    @asynccontextmanager
    async def lifespan(_: FastMCP[Any]) -> AsyncIterator[dict[str, Any]]:
        deps = await factory()
        try:
            yield {"deps": deps}
        finally:
            await deps.aclose()

    return lifespan


def get_deps(ctx: Context) -> Deps:
    deps = ctx.lifespan_context["deps"]
    assert isinstance(deps, Deps)
    return deps
