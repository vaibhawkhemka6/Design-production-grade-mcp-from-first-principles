"""Tasks extension (long-running tools) via fastmcp-tasks.

A tool declared with `@mcp.tool(task=True)` may be answered with a task handle at
once; the client polls `tasks/get` for status, progress and the result, from any
replica. State lives in the backend:

- `memory://` (default): one process, fine for local dev and tests.
- `redis://host:6379/0`: shared by every replica and worker (Compose, Kubernetes).
"""

from __future__ import annotations

import os

from fastmcp_tasks import TasksExtension

TASKS_URL_ENV = "MCP_TASKS_URL"


def tasks_extension(url: str | None = None) -> TasksExtension:
    return TasksExtension(url=url or os.environ.get(TASKS_URL_ENV, "memory://"))
