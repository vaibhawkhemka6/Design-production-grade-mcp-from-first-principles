"""Pytest fixtures for PeopleDesk, loaded as a plugin (`-p peopledesk.testing`)
by foundations/tests and the cross-cutting tests in tests/.

- One Postgres container per test session (testcontainers; needs Docker).
- Migrations run once into a template database; every test gets a fresh copy,
  so tests never see each other's leave requests.
- The server runs over its real Streamable HTTP app, in-process (no port).
- The payroll provider is the real mock app, called in-process; the LLM is canned.
"""

from __future__ import annotations

import itertools
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import psycopg
import pytest
from fastmcp import Client
from fastmcp.utilities.tests import ASGIServer, asgi_server
from mcp_core.db import Database
from peopledesk_mocks.payroll.app import create_app as create_payroll_app
from testcontainers.postgres import PostgresContainer

from peopledesk.app import create_server
from peopledesk.deps import MIGRATIONS_DIR, Deps
from peopledesk.explainer import CannedExplainer
from peopledesk.payroll import PayrollClient

TEMPLATE_DB = "peopledesk_template"
_db_names = itertools.count()


@pytest.fixture(scope="session")
def postgres() -> Iterator[PostgresContainer]:
    with PostgresContainer("postgres:16-alpine", driver=None) as pg:
        yield pg


def _dsn(pg: PostgresContainer, dbname: str) -> str:
    return (
        f"postgresql://{pg.username}:{pg.password}@{pg.get_container_host_ip()}:"
        f"{pg.get_exposed_port(5432)}/{dbname}"
    )


@pytest.fixture(scope="session")
async def template_db(postgres: PostgresContainer) -> str:
    with psycopg.connect(_dsn(postgres, postgres.dbname), autocommit=True) as conn:
        conn.execute(f"create database {TEMPLATE_DB}")
    db = Database(_dsn(postgres, TEMPLATE_DB))
    await db.open()
    await db.migrate(MIGRATIONS_DIR)
    await db.close()
    return TEMPLATE_DB


@pytest.fixture
def database_url(postgres: PostgresContainer, template_db: str) -> str:
    name = f"test_{next(_db_names)}"
    with psycopg.connect(_dsn(postgres, postgres.dbname), autocommit=True) as conn:
        conn.execute(f"create database {name} template {template_db}")
    return _dsn(postgres, name)


@pytest.fixture
def payroll_app():  # type: ignore[no-untyped-def]
    return create_payroll_app()


@pytest.fixture
async def server(database_url: str, payroll_app) -> AsyncIterator[ASGIServer]:  # type: ignore[no-untyped-def]
    async def deps() -> Deps:
        db = Database(database_url, max_size=5)
        await db.open()
        http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=payroll_app), base_url="http://payroll"
        )
        return Deps(
            db=db,
            payroll=PayrollClient(http, total_timeout_s=1.0),
            explainer=CannedExplainer(),
            onboarding_step_seconds=0.3,
        )

    async with asgi_server(create_server(deps), stateless_http=True) as running:
        yield running


@pytest.fixture
def connect(server: ASGIServer):  # type: ignore[no-untyped-def]
    """`async with connect("dev-ravi") as client:` - a client acting as that dev key."""

    @asynccontextmanager
    async def _connect(dev_key: str | None, **kwargs) -> AsyncIterator[Client[Any]]:  # type: ignore[no-untyped-def]
        headers = {"Authorization": f"Bearer {dev_key}"} if dev_key else {}
        async with server.client(headers=headers, **kwargs) as client:
            yield client

    return _connect
