# Design a Production-Grade MCP Server from First Principles

Building a production-grade, multi-tenant
[Model Context Protocol (MCP)](https://modelcontextprotocol.io) server from first
principles, through five case studies. Each case study is set in the industry
that makes one part of the syllabus unavoidable, and each one adds a layer to a
shared core.

**Scope:** Beginner and Intermediate concepts only.

## The five case studies

| # | Part | Folder | Case study | Industry |
|---|------|--------|------------|----------|
| 1 | Foundations | [foundations/](foundations/) | PeopleDesk MCP | HR / People Ops |
| 2 | Security | `security/` (later) | CareDesk MCP | Healthcare |
| 3 | Resilience | `resilience/` (later) | TripOps MCP | Corporate travel |
| 4 | Scalability | `scalability/` (later) | ShopAssist MCP | E-commerce flash sale |
| 5 | Observability | `observability/` (later) | InsightMCP | Data analytics copilot |

## Repository layout

```
core/            Shared core, built once and reused by every case study
infra/           Docker Compose (Postgres, Redis, OTel collector, Jaeger, Prometheus, Grafana) + Kubernetes
foundations/     PeopleDesk MCP   (HR), with its own mocks/ (fake payroll provider)
                 security/, resilience/, scalability/, observability/
                 are added one at a time as their milestone starts, each with its own mocks/
clients/         Claude Desktop config (the client) and test clients
tests/           Cross-case isolation, failure-injection and load tests
docs/            Implementation plan, ADRs, sequence diagrams, runbooks, milestone write-ups
```

Each case-study folder holds only its own domain tools, its own fake downstream
services (`mocks/`) and a checklist of the concepts it covers. Anything reusable goes into [core/](core/).

## Build order

The full milestone-by-milestone plan is in
[docs/implementation-plan.md](docs/implementation-plan.md).

Each case study adds a layer to `core/`, so build them in order:

1. **PeopleDesk** adds the base server, tools, transports and request context (single company, no tenants).
2. **CareDesk** adds multi-tenancy, OAuth, authorization, row-level security and sandboxing.
3. **TripOps** adds idempotency, timeouts, retries, circuit breakers and Tasks.
4. **ShopAssist** adds horizontal scale, caching, queues and autoscaling.
5. **InsightMCP** adds tracing, SLOs, metering and audit.

## Stack

Python 3.12, FastMCP 4.2.7 (on the official MCP Python SDK), Postgres, Redis and OpenTelemetry.

## Run PeopleDesk

Needs [uv](https://docs.astral.sh/uv/) and Docker.

```bash
uv sync
```

Run the tests (starts a throwaway Postgres container):

```bash
uv run pytest
```

Run the whole stack (Postgres, Redis, payroll mock, PeopleDesk over HTTP on port 8000):

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

Connect any MCP client to `http://localhost:8000/mcp` with the header
`Authorization: Bearer dev-ravi` (other keys are in `foundations/config/dev_keys.yaml`).

### Connect Claude Desktop (Streamable HTTP)

Claude Desktop is the client for this project, talking to the server over
Streamable HTTP. Its built-in remote connectors expect OAuth (added in CareDesk),
so until then a small local bridge, [`mcp-remote`](https://www.npmjs.com/package/mcp-remote),
forwards to the HTTP endpoint and adds the dev-key header. It needs Node.js.

With the Compose stack running, merge [clients/hosts/claude_desktop_config.json](clients/hosts/claude_desktop_config.json)
into `~/Library/Application Support/Claude/claude_desktop_config.json` and restart
Claude Desktop. Change `Bearer dev-ravi` to act as someone else (`dev-meera` sees the HR-admin tools).

`explain_payslip` calls Claude when `PEOPLEDESK_LLM=claude` (the default outside
Compose). Sign in with `ant auth login` or set `ANTHROPIC_API_KEY`; `canned` needs neither.

## License

[MIT](LICENSE)
