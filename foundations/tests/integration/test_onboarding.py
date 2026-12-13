"""start_onboarding is a long-running task: progress, result, cancellation."""

import asyncio

import psycopg
from fastmcp_tasks.client import call_tool_task


async def test_onboarding_runs_as_a_task(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-meera") as client:
        task = await call_tool_task(
            client, "start_onboarding", {"new_hire_name": "Kiran Rao", "start_date": "2027-01-11"}
        )
        result = await task.result()
        onboarding_id = result.structured_content["onboarding_id"]
        status = await client.call_tool("get_onboarding_status", {"onboarding_id": onboarding_id})
    assert status.structured_content["status"] == "completed"
    assert status.structured_content["steps_done"] == status.structured_content["steps_total"]


async def test_onboarding_can_be_cancelled(connect, database_url) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-meera") as client:
        task = await call_tool_task(
            client, "start_onboarding", {"new_hire_name": "Kiran Rao", "start_date": "2027-01-11"}
        )
        await asyncio.sleep(0.4)
        await task.cancel()
        final = await task.wait(timeout=10)
    assert final.status == "cancelled"

    # The tool saw the cancellation and recorded it, so HR can see where it stopped.
    for _ in range(20):
        async with await psycopg.AsyncConnection.connect(database_url) as conn:
            row = await (
                await conn.execute("select status, steps_done from onboarding_runs")
            ).fetchone()
        if row and row[0] == "cancelled":
            break
        await asyncio.sleep(0.1)
    assert row is not None and row[0] == "cancelled" and row[1] < 3
