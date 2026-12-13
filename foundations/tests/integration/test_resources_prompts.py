"""Resources the app can attach, and prompts the user can pick."""


async def test_static_and_templated_resources(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        uris = {str(r.uri) for r in await client.list_resources()}
        templates = {t.uriTemplate for t in await client.list_resource_templates()}
        policy = await client.read_resource("peopledesk://policies/leave")
        holidays = await client.read_resource("peopledesk://holidays/2026")
    assert {"peopledesk://handbook", "peopledesk://policies/leave"} <= uris
    assert "peopledesk://holidays/{year}" in templates
    assert "leave" in policy[0].text.lower()
    assert "2026-12-25" in holidays[0].text


async def test_prompts(connect) -> None:  # type: ignore[no-untyped-def]
    async with connect("dev-ravi") as client:
        names = {p.name for p in await client.list_prompts()}
        prompt = await client.get_prompt("explain_my_payslip", {"month": "2026-10"})
    assert {"onboarding_checklist", "explain_my_payslip"} <= names
    assert "2026-10" in prompt.messages[0].content.text
