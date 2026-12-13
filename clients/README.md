# clients/

The client is **Claude Desktop**, connected over Streamable HTTP. There is no custom agent client.

- `testclient/`: a scripted MCP client (stdio and Streamable HTTP) used by integration tests to assert on raw messages.
- `hosts/claude_desktop_config.json`: connects Claude Desktop to PeopleDesk at `http://localhost:8000/mcp` through the `mcp-remote` bridge, which adds the dev-key header. From CareDesk on, Claude Desktop connects directly with OAuth.
