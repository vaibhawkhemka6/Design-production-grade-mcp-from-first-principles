"""Who is calling decides what they see and what they may do."""

import pytest
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError

EVERYONE = {"get_leave_balance", "list_holidays", "apply_leave", "get_payslip", "explain_payslip"}


async def _tool_names(connect, key: str) -> set[str]:  # type: ignore[no-untyped-def]
    async with connect(key) as client:
        return {t.name for t in await client.list_tools()}


async def test_tool_list_depends_on_role(connect) -> None:  # type: ignore[no-untyped-def]
    employee = await _tool_names(connect, "dev-ravi")
    manager = await _tool_names(connect, "dev-arjun")
    hr = await _tool_names(connect, "dev-meera")

    assert employee == EVERYONE
    assert manager == EVERYONE | {"search_employees"}
    assert hr == EVERYONE | {"search_employees", "start_onboarding", "get_onboarding_status"}


async def test_hidden_tool_is_also_refused_when_called(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        with pytest.raises(ToolError, match=r"\[permanent\]"):
            await client.call_tool("search_employees", {"query": "a"})


@pytest.mark.parametrize("key", [None, "dev-nobody"])
async def test_missing_or_unknown_key_fails_closed(connect, key) -> None:  # type: ignore[no-untyped-def]
    async with connect(key) as client:
        with pytest.raises(MCPError, match=r"credentials|Unknown"):
            await client.list_tools()
        with pytest.raises(ToolError, match=r"\[permanent\]"):
            await client.call_tool("get_leave_balance", {})


async def test_annotations_tell_the_client_what_is_safe(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-meera") as client:
        tools = {t.name: t for t in await client.list_tools()}
    assert tools["get_leave_balance"].annotations.readOnlyHint is True
    assert tools["apply_leave"].annotations.idempotentHint is False
    assert tools["start_onboarding"].annotations.destructiveHint is True
    assert tools["get_payslip"].annotations.openWorldHint is True
