"""Leave balance, holidays, and apply_leave's ask-the-user round trip."""

import pytest
from fastmcp.exceptions import ToolError


async def test_balance_is_the_callers_own(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        result = await client.call_tool("get_leave_balance", {})
    assert result.structured_content == {
        "employee_id": "E001",
        "balances": {"casual": 6, "sick": 8, "earned": 4},
    }


async def test_holidays_for_a_year(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-sara") as client:
        result = await client.call_tool("list_holidays", {"year": 2026})
    dates = [h["date"] for h in result.structured_content["holidays"]]
    assert "2026-12-25" in dates and all(d.startswith("2026") for d in dates)


async def test_apply_leave_skips_weekend_and_holiday(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        result = await client.call_tool(
            "apply_leave",
            {"start_date": "2026-12-23", "end_date": "2026-12-27", "leave_type": "casual"},
        )
        balance = await client.call_tool("get_leave_balance", {})
    applied = result.structured_content
    assert applied["days_counted"] == 2
    assert "2026-12-25" in applied["days_skipped"]
    assert balance.structured_content["balances"]["casual"] == 4


async def test_missing_leave_type_asks_the_user_then_finishes(connect) -> None:  # type: ignore[no-untyped-def]
    asked: list[str] = []

    async def answer(message, response_type, params, context):  # type: ignore[no-untyped-def]
        asked.append(message)
        return {"value": "earned"}

    async with connect("dev-ravi", elicitation_handler=answer) as client:
        result = await client.call_tool(
            "apply_leave", {"start_date": "2027-01-04", "end_date": "2027-01-05"}
        )
    assert len(asked) == 1 and "casual" in asked[0].lower()
    assert result.structured_content["leave_type"] == "earned"
    assert result.structured_content["remaining_balance"] == 2


async def test_declining_the_question_files_nothing(connect) -> None:  # type: ignore[no-untyped-def]
    from fastmcp.client.elicitation import ElicitResult

    async def decline(message, response_type, params, context):  # type: ignore[no-untyped-def]
        return ElicitResult(action="decline")

    async with connect("dev-ravi", elicitation_handler=decline) as client:
        with pytest.raises(ToolError, match=r"\[user_fixable\]"):
            await client.call_tool(
                "apply_leave", {"start_date": "2027-01-04", "end_date": "2027-01-05"}
            )
        balance = await client.call_tool("get_leave_balance", {})
    assert balance.structured_content["balances"]["earned"] == 4


async def test_not_enough_days_is_user_fixable(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-sara") as client:
        with pytest.raises(ToolError, match=r"\[user_fixable\].*earned"):
            await client.call_tool(
                "apply_leave",
                {"start_date": "2027-01-04", "end_date": "2027-01-08", "leave_type": "earned"},
            )


async def test_end_before_start_is_user_fixable(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        with pytest.raises(ToolError, match=r"\[user_fixable\]"):
            await client.call_tool(
                "apply_leave",
                {"start_date": "2027-01-05", "end_date": "2027-01-04", "leave_type": "sick"},
            )
