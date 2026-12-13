# core/

The shared core. Every case-study server is built on it, so a case study adds
only its own domain tools and the concepts it showcases.

A module is added by the first case study that needs it, then extended by later
ones. Nothing in here knows about HR, clinics, trips, stores or warehouses.

## Modules

| Module | What it does | Added by | Extended by |
|---|---|---|---|
| `server/` | `build_server()` over FastMCP (which handles transports, `_meta`, `server/discover`, `Mcp-Method`/`Mcp-Name`); identity from dev keys, per-role `tools/list` filtering, tool-call logs, `/healthz` | PeopleDesk | CareDesk (scope filtering), ShopAssist (dynamic tool loading) |
| `tenancy/` | Request-scoped tenant context from token claims, per-tenant config and plan tiers, silo vs pool routing | CareDesk | |
| `db/` | Connection pool, SQL migration runner, tenant-scoped queries, row-level security with transaction-local context (`SET LOCAL`) | PeopleDesk (pool) | CareDesk (tenant scoping, RLS), ShopAssist (PgBouncer, read replicas) |
| `tasks/` | Tasks extension via `fastmcp-tasks`: memory locally, Redis when deployed (`MCP_TASKS_URL`) | PeopleDesk | TripOps, ShopAssist |
| `auth/` | JWT validation (pinned alg, `iss`, `aud`, `exp`, JWKS rotation), Protected Resource Metadata, scopes to tools, RBAC + ABAC, revocation, step-up | CareDesk | |
| `safety/` | Schema validation helpers, SSRF guard, PHI/PII redaction, untrusted-output tagging, sandbox runner | CareDesk | |
| `ratelimit/` | Per-tenant rate limits and quotas: shared Redis counter with atomic increment | CareDesk | ShopAssist |
| `resilience/` | Error taxonomy (`errors.py`, added by PeopleDesk), timeouts + deadline propagation, retries with full jitter and a retry budget, circuit breaker, bulkheads, load shedding | TripOps | |
| `idempotency/` | Operation key, claim, call, store result; reconcile before retry on unknown outcome | TripOps | ShopAssist (checkpointed jobs) |
| `queue/` | Queue + workers, per-tenant fair queuing, checkpoints, dead-letter queue | TripOps | ShopAssist |
| `cache/` | Tenant-scoped cache-aside, TTLs, event-driven invalidation, stale-while-revalidate, request coalescing | ShopAssist | |
| `telemetry/` | OpenTelemetry setup, structured JSON logs, RED metrics, `traceparent` from `_meta`, cardinality rules, tail sampling | PeopleDesk (basic logs) | InsightMCP |
| `audit/` | Insert-only audit records, readable only by a security role, per-tenant export | CareDesk | InsightMCP |
| `metering/` | Usage events with idempotent IDs, aggregated cost table, budget caps | InsightMCP | |

## Rules

- Tenant and user come from validated token claims, never from headers or tool arguments. Missing identity fails closed.
- Tenant context is passed explicitly per request, never stored in a global.
- RLS context is transaction-local, so a pooled connection never carries one tenant's context into the next request.
- Retry at one layer only.
