"""Interleaved calls from different users never see each other's context.

The server keeps identity per request (no sessions, no globals). This fires
200 calls at once from two users and checks every answer belongs to its caller.
"""

import asyncio

EXPECTED = {"dev-ravi": "E001", "dev-sara": "E004"}


async def test_200_interleaved_calls_never_mix_users(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as ravi, connect("dev-sara") as sara:
        clients = {"dev-ravi": ravi, "dev-sara": sara}
        # 200 calls: both users, alternating a DB-backed and a provider-backed tool.
        calls = [(key, i % 2 == 0) for i in range(100) for key in EXPECTED]

        async def call(key: str, leave: bool) -> tuple[str, str]:
            if leave:
                result = await clients[key].call_tool("get_leave_balance", {})
            else:
                result = await clients[key].call_tool("get_payslip", {"month": "2026-10"})
            return key, result.structured_content["employee_id"]

        results = await asyncio.gather(*(call(k, leave) for k, leave in calls))

    assert len(results) == 200
    assert all(EXPECTED[key] == got for key, got in results)
