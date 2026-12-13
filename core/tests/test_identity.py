from pathlib import Path

import pytest
from mcp_core.server.identity import DEV_KEY_ENV, DevKeyResolver, IdentityError

KEYS = """
dev_keys:
  - {key: k-ravi, user_id: E001, name: Ravi, roles: [employee], client: agent}
"""


@pytest.fixture
def resolver(tmp_path: Path) -> DevKeyResolver:
    path = tmp_path / "keys.yaml"
    path.write_text(KEYS)
    return DevKeyResolver.from_yaml(path)


def test_http_bearer_key_resolves_user_and_principal(resolver: DevKeyResolver) -> None:
    user, principal = resolver.resolve(authorization="Bearer k-ravi", transport="http")
    assert user.id == "E001" and "employee" in user.roles
    assert str(principal) == "E001 via agent"


@pytest.mark.parametrize("header", [None, "", "Bearer ", "Basic k-ravi", "Bearer nope"])
def test_bad_or_missing_http_credentials_fail_closed(
    resolver: DevKeyResolver, header: str | None
) -> None:
    with pytest.raises(IdentityError):
        resolver.resolve(authorization=header, transport="http")


def test_stdio_reads_key_from_env(
    resolver: DevKeyResolver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DEV_KEY_ENV, "k-ravi")
    user, _ = resolver.resolve(authorization=None, transport="stdio")
    assert user.name == "Ravi"


def test_stdio_ignores_http_header(
    resolver: DevKeyResolver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(DEV_KEY_ENV, raising=False)
    with pytest.raises(IdentityError):
        resolver.resolve(authorization="Bearer k-ravi", transport="stdio")
