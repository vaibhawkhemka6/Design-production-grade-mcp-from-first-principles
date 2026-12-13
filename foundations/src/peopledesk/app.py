"""PeopleDesk: the Foundations case study's MCP server.

uv run peopledesk                      # stdio (Claude Desktop); needs MCP_DEV_KEY
uv run peopledesk --transport http     # Streamable HTTP on :8000/mcp
"""

from __future__ import annotations

import argparse

from mcp_core.server import CoreMCP, DevKeyResolver, build_server, run

from peopledesk import prompts, resources, tools
from peopledesk.deps import DEV_KEYS_FILE, DepsFactory, deps_from_env, lifespan_for

INSTRUCTIONS = (
    "PeopleDesk is the company's HR system. It answers for the employee you are talking "
    "to: leave balances and requests, holidays, payslips, and (for HR) onboarding. "
    "Never pass another employee's ID unless the user is HR and asked for it."
)


def create_server(
    deps_factory: DepsFactory = deps_from_env, *, tasks_url: str | None = None
) -> CoreMCP:
    server = build_server(
        "PeopleDesk",
        version="0.1.0",
        instructions=INSTRUCTIONS,
        identity=DevKeyResolver.from_yaml(DEV_KEYS_FILE),
        lifespan=lifespan_for(deps_factory),
        tasks_url=tasks_url,
    )
    tools.register_all(server)
    resources.register(server)
    prompts.register(server)
    return server


def main() -> None:
    parser = argparse.ArgumentParser(prog="peopledesk")
    parser.add_argument("--transport", choices=["stdio", "http"], default=None)
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    run(create_server(), transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
