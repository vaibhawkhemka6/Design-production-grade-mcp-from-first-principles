# foundations/mocks

PeopleDesk's fake payroll provider. It is its own small package
(`peopledesk-mocks`) so it runs as a separate service, the way a real payroll
system would, and never ships inside the PeopleDesk server image.

```bash
uv run mock-payroll   # http://localhost:8100
```

| Endpoint | What |
|---|---|
| `GET /payslips/{employee_id}/{month}` | Same payslip every time for the same input. 404 for an unknown employee or a future month, 400 for a bad month |
| `POST /_faults` | Break it on purpose: `{"delay_ms": 2000}`, `{"fail_rate": 0.5}` (503 + `Retry-After: 2`), `{"drop": true}` (never replies) |
| `DELETE /_faults` | Back to healthy |
| `GET /healthz` | Liveness |

Still to do: `duplicate` and `reorder` toggles.
