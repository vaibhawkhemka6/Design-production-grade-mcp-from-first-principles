"""search_employees pages with an opaque cursor."""


async def test_pages_through_everyone(connect) -> None:  # type: ignore[no-untyped-def]
    seen: list[str] = []
    cursor = None
    async with connect("dev-arjun") as client:
        while True:
            args = {"query": "a", "limit": 2} | ({"cursor": cursor} if cursor else {})
            page = (await client.call_tool("search_employees", args)).structured_content
            seen += [e["id"] for e in page["employees"]]
            cursor = page["next_cursor"]
            if not cursor:
                break
    assert seen == ["E001", "E002", "E003", "E004"]


async def test_search_by_name(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-meera") as client:
        page = (await client.call_tool("search_employees", {"query": "sara"})).structured_content
    assert [e["name"] for e in page["employees"]] == ["Sara Thomas"]
