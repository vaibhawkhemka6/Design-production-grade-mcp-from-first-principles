# 1. Foundations: PeopleDesk MCP (HR / People Ops)

**Goal:** one hosted, stateless MCP server that serves HR tools to a
company's employees, used from Claude Desktop over Streamable HTTP.

**Scenario:** an HR platform gives a company's employees an AI assistant: "How many leave days do I have?", "Apply for leave Dec 23–27",
"What's our parental leave policy?", "Start onboarding for our new hire Priya."

- **Users:** employees, managers, HR admins
- **Clients:** in the scenario, a Slack bot, web portal and Claude Desktop. In this build, Claude Desktop is the client, connected over Streamable HTTP.
- **Tools:** `get_leave_balance`, `apply_leave`, `list_holidays`, `get_payslip`, `start_onboarding`, `search_employees`
- **Resources:** employee handbook, leave policy, holiday calendar
- **Prompts:** onboarding checklist, explain my payslip

**Adds to core/:** `server/`, `db/`, `tasks/`, basic `telemetry/`


### 1. Architecture

- [ ] **Host**: the app the user talks to: Claude Desktop. *Read:* `03-GettingStarted/12-mcp-hosts`
- [ ] **Client**: one per server connection, inside the host. Claude Desktop holds one MCP client for PeopleDesk (through the `mcp-remote` bridge until OAuth arrives in CareDesk).
- [ ] **Server**: PeopleDesk. Owns HR data and rules; never sees the LLM.
- [ ] **Server primitives**:
  - Tools: `apply_leave`, `get_leave_balance`, `start_onboarding`.
  - Resources: employee handbook, leave policy, holiday calendar.
  - Prompts: "Onboarding checklist", "Explain my payslip".
- [ ] **Client-side input (elicitation)**: `apply_leave` without a leave type returns `InputRequiredResult` ("Casual, sick or earned?"); Claude Desktop asks Ravi and re-issues the call with `requestState`.

### 2. Information flow

- [ ] **Request lifecycle**: the 2026 spec is stateless, with no `initialize` handshake. The client calls `server/discover` once, then each request carries its protocol version and capabilities in `_meta`. *Read:* `05-AdvancedTopics/mcp-protocol-features`
- [ ] **The leave request end to end**: discover → `tools/list` → `tools/call list_holidays` + `get_leave_balance` in parallel → `tools/call apply_leave` → `InputRequiredResult` → re-issued call → result → final answer. Drawn as a sequence diagram in `docs/sequences/`.

### 3. Protocol layers

- [ ] **Data layer**: JSON-RPC 2.0. A `tools/call` request has an `id`, and its response has the same `id`. Notifications have no `id` and get no reply. Failures use the error object.
- [ ] **Transport layer, local**: stdio. Supported by the server (`--transport stdio`) and used to explain the difference; not how we connect.
- [ ] **Transport layer, remote**: Streamable HTTP, the transport we use. One endpoint (`/mcp`), a POST per message, and the response streams back.
- [ ] **Classic HTTP streaming vs MCP streaming**: classic streaming sends one response in chunks. In MCP, progress, cancellation and other events arrive as notifications while the request runs, and the main response comes last. `start_onboarding` shows this.
- [ ] **SSE → Streamable HTTP**: why the separate SSE endpoint was replaced by a single endpoint. *Read:* `03-GettingStarted/06-http-streaming`
- [ ] **Assignment: build your own streaming MCP app**: a tiny server whose tool streams progress, called from MCP Inspector so the raw messages are visible.

### 4. Protocol messages

- [ ] **Request metadata (`_meta`)**: protocol version, client capabilities and `traceparent` on every request; `Mcp-Method` / `Mcp-Name` headers mirror the body.
- [ ] **Discovery messages**: `server/discover`, `tools/list`, `resources/list`, `prompts/list`. `tools/list` shows onboarding tools only to HR admins.
- [ ] **Execution messages**: `tools/call`, `resources/read`, `prompts/get`.
- [ ] **Client-side input requests**: `InputRequiredResult` + `requestState` (see elicitation above). Never ask for passwords or secrets this way.
- [ ] **Message structures**: request, result, error and notification, shown with real PeopleDesk messages from `--show-protocol`.
- [ ] **Tool annotations**: `get_leave_balance` is `readOnlyHint`; `apply_leave` is not idempotent; `start_onboarding` is `destructiveHint`; `explain_payslip` is `openWorldHint`. The agent asks for confirmation before destructive tools.

### 5. Notifications

- [x] **Progress notifications**: `start_onboarding` reports "laptop ordered (1/3)", "email created (2/3)", "Slack invite sent (3/3)".
- [x] **Cancellation**: HR presses Ctrl-C in the agent; the server stops before the next onboarding step.

### 6. Tasks extension

- [ ] **Async tasks for long-running work**: `start_onboarding` returns a task handle at once. The agent polls `tasks/get` for status and the result, from any pod. In the 2026 spec this replaces resuming a dropped SSE stream. *Built in:* `core/tasks/`

## What's here

Everything PeopleDesk-specific lives in this folder, including its fake payroll
provider. The shared server plumbing is in `core/`, Docker/Compose in `infra/`.

| Path | What |
|---|---|
| `src/peopledesk/app.py` | `create_server()`, CLI entry point (`uv run peopledesk --transport stdio\|http`) |
| `src/peopledesk/tools/` | `leave.py`, `payslips.py`, `employees.py`, `onboarding.py` |
| `src/peopledesk/resources/`, `prompts/`, `content/` | Handbook, leave policy, `holidays/{year}`; the two prompts |
| `src/peopledesk/repository.py` | All SQL |
| `src/peopledesk/payroll.py`, `explainer.py` | Payroll client (errors mapped to the taxonomy); Claude or canned explainer |
| `src/peopledesk/deps.py` | Dependencies from environment variables |
| `src/peopledesk/testing.py` | Pytest fixtures (Postgres container, in-process server, `connect(dev_key)`) |
| `migrations/` | Schema and seed data (one company, four employees) |
| `config/dev_keys.yaml` | Dev API keys → user and roles (replaced by OAuth in CareDesk) |
| `mocks/` | Package `peopledesk-mocks`: the fake payroll provider (`uv run mock-payroll`, port 8100) with fault toggles. See [mocks/README.md](mocks/README.md) |
| `tests/unit`, `tests/integration` | Fast tests; tests over the real Streamable HTTP app |


## Build steps

1. Scaffold the server with 3 read-only tools (`get_leave_balance`, `list_holidays`, `get_payslip`), strict schemas, descriptions written as prompts.
2. Add resources (handbook, leave policy) and prompts (onboarding checklist).
3. Run over Streamable HTTP in a container; connect Claude Desktop and MCP Inspector.
4. Send `Mcp-Method`/`Mcp-Name` headers; read version and capabilities from `_meta`.
5. Add Postgres; resolve the user once per request and pass it explicitly in the request context.
6. Add `apply_leave` (non-idempotent) and `start_onboarding` (destructive, long-running → Task + progress + cancellation).
7. `apply_leave` without a leave type returns `InputRequiredResult` and finishes on the re-issued call.
8. Make state explicit: `start_onboarding` returns `onboarding_id`; later calls pass it back.
9. Walk through the leave request in Claude Desktop and watch the calls in the server's `tool.call` logs.
10. Filter `tools/list` by role (onboarding for HR admins, employee search for managers and HR admins).

## How it runs

Claude Desktop connects to PeopleDesk over Streamable HTTP through the `mcp-remote` bridge.

Editable diagram: [foundations/diagrams/foundations-architecture.excalidraw](diagrams/foundations-architecture.excalidraw)
(open it at [excalidraw.com](https://excalidraw.com) via *Open*, or with the VS Code Excalidraw extension).

```
                 +------------------------------+
                 |        Claude Desktop        |
                 |      model + MCP client      |
                 +------------------------------+
                                |  stdio, JSON-RPC
                                v
                 +------------------------------+
                 |   mcp-remote bridge (npx)    |
                 |       adds Bearer key        |
                 +------------------------------+
                                |  HTTP POST /mcp :8000
- - - - - - - - - - - - - - - - | - - - - - - - - - - - - - - - - -
:  Docker compose               v                                  :
:  +-----------------------------------------------------------+   :
:  |  PeopleDesk MCP server (FastMCP, stateless HTTP)          |   :
:  |                                                           |   :
:  |  +-------------+    +---------------+    +-------------+  |   :
:  |  |  Identity   | -> |  Role filter  | -> |  Telemetry  |  |   :
:  |  | key to user |    | hides tools   |    | status +    |  |   :
:  |  +-------------+    +---------------+    | latency     |  |   :
:  |                                          +-------------+  |   :
:  |  +-----------------------------------------------------+  |   :
:  |  |          Tools  |  Resources  |  Prompts            |  |   :
:  |  +-----------------------------------------------------+  |   :
:  +-----------------------------------------------------------+   :
:         |                      |                      |          :
:         v                      v                      v          :
:  +----------------+    +----------------+    +----------------+  :
:  | Postgres :5432 |    |  Redis :6379   |    | Payroll mock   |  :
:  | employees,     |    |  task state    |    | :8100 payslips |  :
:  | leave, runs    |    |                |    | over HTTP      |  :
:  +----------------+    +----------------+    +----------------+  :
- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
```

### Components

| Component | What it does |
|---|---|
| **Claude Desktop** | The host. Runs the model and the MCP client, lists tools, and shows resources and prompts in its **+** menu. |
| **mcp-remote** | Bridge started by Claude Desktop with `npx`. Speaks stdio to the app and Streamable HTTP to the server, adding `Authorization: Bearer <dev key>`. Config: `clients/hosts/claude_desktop_config.json`. |
| **PeopleDesk server** | FastMCP 4.2.7 on spec 2026-07-28. Stateless: no sessions, any copy can serve any request. Code in `src/peopledesk`, shared parts in `core/`. |
| **Identity** | Maps the bearer key to a user via `config/dev_keys.yaml`. Unknown key: rejected. |
| **Role filter** | Hides tools the caller's role can't use from `tools/list`, and refuses calls to them with a `[permanent]` error. Employees see 5 tools, managers 6, HR admins 8. |
| **Telemetry** | Records status (ok, tool_error, exception) and latency per call. |
| **Postgres** | Employees, leave balances and requests, holidays, onboarding runs. |
| **Redis** | Task state for `start_onboarding`, so any replica can answer `tasks/get`. |
| **Payroll mock** | Separate HTTP service for payslips, with fault injection (`POST /_faults`) to test retryable errors. Code in `mocks/`. |

### A request, end to end

"How much leave do I have?"

1. The model picks `get_leave_balance`; Claude Desktop sends `tools/call` over stdio.
2. `mcp-remote` forwards it as `POST /mcp` with the bearer key.
3. Identity resolves the user, Role filter allows the tool, Telemetry starts timing.
4. The tool reads Postgres and returns structured JSON; the reply goes back the same way.

Other paths:

- **Payslips** call the payroll mock; a 503 there becomes a `[retryable]` tool error.
- **Onboarding** runs as a task (about 40 s, with progress). Its state lives in Redis.
- **Missing leave type** in `apply_leave` returns `InputRequiredResult`; the client asks the user and re-issues the call.
- **Resources and prompts** go through the same chain, but only when the user picks them from the **+** menu. The model can't fetch them itself.

### Run it

```bash
docker compose -f infra/docker/docker-compose.yml up --build
```

- Health: `curl localhost:8000/healthz`
- Fresh seed: `docker compose -f infra/docker/docker-compose.yml down -v`, then `up` again.
- Switch user: change `AUTH_HEADER` in the Claude Desktop config (`dev-ravi-desktop`, `dev-sara`, `dev-arjun`, `dev-meera`) and restart the app.

### Queries to try in Claude Desktop

Who you are depends on the bearer key:

| Key | User | Role | Tools |
|---|---|---|---|
| `dev-ravi-desktop` | Ravi Kumar (E001) | employee | 5 |
| `dev-sara` | Sara Thomas (E004) | employee | 5 |
| `dev-arjun` | Arjun Mehta (E003) | manager | 6 (employee tools + `search_employees`) |
| `dev-meera` | Meera Iyer (E002) | hr_admin | 8 |

Fresh-seed balances: Ravi has casual 6, sick 8, earned 4. Meera has casual 8, sick 8, earned 15.
Holidays include Dec 25 2026, Jan 1 2027 and Jan 26 2027.

#### As an employee (Ravi)

Everyday questions:

| Ask | What happens |
|---|---|
| How much leave do I have? | `get_leave_balance`: casual, sick, earned |
| What are the company holidays in 2027? | `list_holidays` |
| Show my payslip for November 2026. | `get_payslip` calls the payroll service |
| Explain my November 2026 payslip in simple words. | `explain_payslip` |
| Apply earned leave from Dec 23 to Dec 27, 2026. | Filed as pending. Charges 2 days: Dec 25 is a holiday and Dec 26–27 are a weekend |

The server asks you something mid-call (`InputRequiredResult`):

| Ask | What happens |
|---|---|
| Apply leave from Jan 4 to Jan 5, 2027. | No leave type given, so Claude asks: casual, sick or earned? Answer, and it files |
| Same, then decline the question | `[user_fixable]` nothing was filed |

Mistakes the model can fix (`[user_fixable]`):

| Ask | What happens |
|---|---|
| Apply casual leave from Jan 4 to Jan 15, 2027. | Not enough casual leave (needs 10 working days, has at most 6). Claude suggests a shorter range or another type |
| Apply sick leave from Jan 10 to Jan 5, 2027. | End date before start date |
| Apply leave from Dec 26 to Dec 27, 2026. | Every day is a weekend or holiday, so no leave is needed |
| Apply earned leave from Jan 1 to Apr 30, 2027. | Longer than 60 days goes through HR |
| Show my payslip for March 2027. | No payslip yet: payslips exist up to last month |

Things an employee can't do:

| Ask | What happens |
|---|---|
| Start onboarding for Kiran Rao joining 2027-01-11. | Claude can't: `start_onboarding` is hidden from employees |
| Search the employee directory for Meera. | Same: `search_employees` is for managers and HR only |
| Show Meera's payslip for November 2026. | `[permanent]` you can only read your own payslip |
| What's Sara's leave balance? | Balances only answer for the caller |

#### As HR (Meera)

Everything above works for Meera too (with her own balances), plus:

| Ask | What happens |
|---|---|
| Search the employee directory for Ravi. | `search_employees` |
| Find everyone with "peopledesk" in their email, 2 at a time, then show the next page. | Paged results with `next_cursor` |
| Show Ravi's (E001) payslip for November 2026. | Allowed for HR |
| Start onboarding for Kiran Rao joining on 2027-01-11. | Runs as a task, about 40 s, with progress: Order laptop (1/3), Create email account (2/3), Send Slack invite (3/3) |
| What's the status of that onboarding? | `get_onboarding_status`: completed, 3 of 3 steps |
| Start onboarding for Priya Nair joining 2027-02-01, then cancel it while it runs. | Task is cancelled. Asking for its status shows cancelled and how many steps were done |

#### Resources and prompts (any user)

These don't come from chat. Click **+** in the message box, then **PeopleDesk**:

| Pick | Then ask or fill in | What happens |
|---|---|---|
| Resource: Leave policy | How many earned leave days carry over? | Up to 30 |
| Resource: Leave policy | Do I need a doctor's note for 3 days of sick leave? | Yes, needed for more than 2 days in a row |
| Resource: Employee handbook | Summarize the handbook. | Answers from the attached text |
| Prompt: explain_my_payslip | month `2026-11` | Claude calls `explain_payslip` and lists deductions and net pay |
| Prompt: onboarding_checklist | `Kiran Rao`, `2027-01-11` | First-week checklist. Say yes to have it call `start_onboarding` (HR only) |

Asking "do you have the employee handbook?" in plain chat won't find it: resources are picked by the user, not fetched by the model.

#### When payroll breaks (retryable errors)

```bash
curl -X POST localhost:8100/_faults -H 'content-type: application/json' -d '{"fail_rate": 1.0}'
```

Then ask "Show my payslip for November 2026." Claude gets `[retryable] The payroll system is busy. Retry after 2s.` and should tell you to try again shortly.
Other faults: `{"delay_ms": 3000}` (slow), `{"drop": true}` (no reply, times out). Back to healthy:

```bash
curl -X DELETE localhost:8100/_faults
```


