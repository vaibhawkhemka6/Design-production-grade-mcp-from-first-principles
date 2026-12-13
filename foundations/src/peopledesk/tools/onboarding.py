"""Onboarding: a long-running, destructive tool run as a Task.

`start_onboarding` takes ~40 seconds (order a laptop, create an email account,
send a Slack invite). It is declared `task=True`: the client gets a task handle
at once and polls `tasks/get` for progress and the result, from any replica.
Cancelling the task stops before the next step and marks the run cancelled.

State is explicit (2026 spec has no sessions): the result carries an
`onboarding_id`, and `get_onboarding_status` takes it back.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations
from mcp_core.resilience.errors import UserFixable
from mcp_core.server import request_context, roles_tags
from pydantic import BaseModel, Field

from peopledesk import repository as repo
from peopledesk.deps import get_deps

STEPS = ("Order laptop", "Create email account", "Send Slack invite")


class OnboardingResult(BaseModel):
    onboarding_id: UUID
    new_hire_name: str
    start_date: date
    status: Literal["completed"]
    steps: list[str]


class OnboardingStatus(BaseModel):
    onboarding_id: UUID
    new_hire_name: str
    start_date: date
    status: Literal["running", "completed", "failed", "cancelled"]
    steps_done: int
    steps_total: int
    requested_by: str
    updated_at: datetime


def register(mcp: FastMCP) -> None:
    @mcp.tool(
        task=True,
        tags=roles_tags("hr_admin"),
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True
        ),
    )
    async def start_onboarding(
        ctx: Context,
        new_hire_name: Annotated[str, Field(min_length=2, max_length=100)],
        start_date: Annotated[date, Field(description="Joining date, ISO format")],
    ) -> OnboardingResult:
        """Start onboarding a new hire: order a laptop, create their email account and
        send a Slack invite. Takes about 40 seconds and runs as a background task with
        progress. Creates real accounts, so confirm the name and date with the user first."""
        rc = await request_context(ctx)
        deps = get_deps(ctx)
        run_id = uuid4()
        async with deps.db.tx() as conn:
            await repo.create_onboarding(
                conn,
                run_id=run_id,
                name=new_hire_name,
                start=start_date,
                steps_total=len(STEPS),
                requested_by=rc.user.id,
            )
        done = 0
        try:
            for done, step in enumerate(STEPS, start=1):
                await asyncio.sleep(deps.onboarding_step_seconds)  # the mocked external work
                async with deps.db.tx() as conn:
                    await repo.update_onboarding(conn, run_id, steps_done=done, status="running")
                await ctx.report_progress(done, len(STEPS), f"{step} ({done}/{len(STEPS)})")
        except asyncio.CancelledError:
            async with deps.db.tx() as conn:
                await repo.update_onboarding(conn, run_id, steps_done=done - 1, status="cancelled")
            raise
        async with deps.db.tx() as conn:
            await repo.update_onboarding(conn, run_id, steps_done=len(STEPS), status="completed")
        return OnboardingResult(
            onboarding_id=run_id,
            new_hire_name=new_hire_name,
            start_date=start_date,
            status="completed",
            steps=list(STEPS),
        )

    @mcp.tool(
        tags=roles_tags("hr_admin"),
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    async def get_onboarding_status(ctx: Context, onboarding_id: UUID) -> OnboardingStatus:
        """Look up an onboarding run by the onboarding_id that start_onboarding returned."""
        await request_context(ctx)
        async with get_deps(ctx).db.tx() as conn:
            row = await repo.onboarding(conn, onboarding_id)
        if row is None:
            raise UserFixable("No onboarding run with that id. Check the onboarding_id.")
        return OnboardingStatus(
            onboarding_id=row["id"], **{k: v for k, v in row.items() if k != "id"}
        )
