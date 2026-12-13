# infra/

Everything needed to run the case studies locally and on Kubernetes.

## Now

| Path | What |
|---|---|
| `docker/python-app.Dockerfile` | One image recipe for every Python service: `--build-arg PACKAGE=peopledesk` (or `peopledesk-mocks`) |
| `docker/docker-compose.yml` | PeopleDesk stack: Postgres 16, Redis 7 (task state), payroll mock (port 8100), PeopleDesk over HTTP (port 8000) |

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

## Planned contents

| Path | What | Needed from |
|---|---|---|
| `docker/` (Compose) | Docker Compose: Postgres, Redis | PeopleDesk |
| `docker/` (Compose) | OpenTelemetry collector, Jaeger, Prometheus, Grafana | PeopleDesk (basic), InsightMCP (full) |
| `docker/` (Compose) | Local authorization server (or config for Auth0 / Entra), vault for EHR credentials | CareDesk |
| `docker/` (Compose) | PgBouncer, Postgres read replica | ShopAssist |
| `sandbox/` | Locked-down container image for code execution: CPU/memory/time limits, read-only FS, no network | CareDesk |
| `k8s/` | Deployments with 3+ replicas behind round-robin L7 load balancing, no stickiness | PeopleDesk |
| `k8s/` | Readiness/liveness probes, graceful shutdown that drains in-flight work | TripOps |
| `k8s/` | HPA on requests/sec, in-flight calls and queue depth (not CPU first), worker deployments | ShopAssist |
| `load/` | Load-test scripts (10× ramp in 2 minutes, one noisy tenant) | ShopAssist |
| `dashboards/` | Grafana dashboards, alert rules, burn-rate alerts | InsightMCP |
