"""Clients on the previous spec (2025-06-18), e.g. a host that hasn't caught up yet.

They use an `initialize` handshake and the MCP-Protocol-Version header. PeopleDesk
must still work for them; only `apply_leave`'s question falls back to a plain error.
"""

import json

from fastmcp.utilities.tests import ASGIServer

OLD = "2025-06-18"


def _rpc(id_: int, method: str, params: dict) -> dict:  # type: ignore[type-arg]
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params}


async def _post(server: ASGIServer, body: dict) -> dict:  # type: ignore[type-arg]
    headers = {
        "Authorization": "Bearer dev-ravi",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": OLD,
    }
    async with server.http_client(headers=headers) as http:
        resp = await http.post("/mcp", json=body)
    data = [line[5:] for line in resp.text.splitlines() if line.startswith("data:")]
    return json.loads(data[-1] if data else resp.text)  # type: ignore[no-any-return]


async def test_old_client_can_initialize_and_call_tools(server: ASGIServer) -> None:
    init = await _post(
        server,
        _rpc(
            1,
            "initialize",
            {
                "protocolVersion": OLD,
                "capabilities": {"elicitation": {}},
                "clientInfo": {"name": "old-host", "version": "1"},
            },
        ),
    )
    assert init["result"]["protocolVersion"] == OLD

    call = await _post(
        server, _rpc(2, "tools/call", {"name": "get_leave_balance", "arguments": {}})
    )
    assert call["result"]["structuredContent"]["employee_id"] == "E001"


async def test_old_client_is_told_to_ask_for_leave_type(server: ASGIServer) -> None:
    call = await _post(
        server,
        _rpc(
            3,
            "tools/call",
            {
                "name": "apply_leave",
                "arguments": {"start_date": "2027-03-01", "end_date": "2027-03-01"},
            },
        ),
    )
    result = call["result"]
    assert result["isError"] is True
    assert "[user_fixable]" in result["content"][0]["text"]
    assert "leave_type" in result["content"][0]["text"]
