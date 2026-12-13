"""Shared core for every case-study MCP server.

Nothing in here knows about HR, clinics, trips or stores. A case study builds its
server with `mcp_core.server.build_server(...)` and adds only its own tools.
"""
