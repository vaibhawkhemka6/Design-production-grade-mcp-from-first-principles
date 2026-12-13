# I built an MCP server from first principles. Here's what the foundations taught me (Part 1)

Dec 8, 2026 · Vaibhaw Khemka

I learn a protocol best by building something real with it. So instead of reading the MCP spec end to end, I built an HR assistant on it, ran it against Claude Desktop, and wrote down each idea as I ran into it. This is that write-up.

MCP (Model Context Protocol) is a standard way for an AI app to use outside systems: your HR database, your calendar, your codebase. Write a server once, and any MCP-capable app can use it. Below are MCP's core ideas one at a time, each with the code from the server I built: **PeopleDesk**.

**Meet PeopleDesk.** An HR assistant for a company's employees. Ravi (an employee) opens Claude Desktop and asks things like:

- "How many leave days do I have?"
- "Apply leave Dec 23–27."
- "What's our leave policy?"

Meera (HR admin) can also ask "Start onboarding for our new hire Kiran." PeopleDesk holds the HR data and the rules. Claude does the talking.

Everything here follows the current MCP spec (2026-07-28). It is **stateless**: no sessions, no handshake, every request stands on its own. I left out the older features that spec removed (sessions, sampling, roots, server logging, the separate SSE endpoint) on purpose: I wanted to learn MCP as it is now, not as it was.

## 1. Architecture: host, client, server

MCP splits an AI app into three roles. Keeping them apart lets one server work with many apps.

![MCP architecture: host, client, server](diagrams/g1-host-client-server.png)

### Host

**The idea.** The host is the app the person talks to. It owns the chat, the LLM and the user's trust. It decides which servers to connect to and asks the user before risky actions.

**In PeopleDesk.** The host is Claude Desktop. Ravi types "Apply leave Dec 23–27" there, and Claude decides which PeopleDesk tools to call.

### Client

**The idea.** The host runs one MCP client per server connection. The client speaks the protocol: it discovers what a server offers, sends requests and receives results. If a host connects to five servers, it runs five clients.

**In PeopleDesk.** Claude Desktop runs one MCP client for PeopleDesk. If Ravi also connected a calendar server, Claude Desktop would run a second client for it, and the two would never see each other's traffic.

### Server

**The idea.** The server wraps a real system and exposes it in MCP's terms. It owns the data and the rules. It never sees the LLM, only well-formed requests, so it must treat every caller as untrusted.

**In PeopleDesk.** PeopleDesk owns employees, leave balances, holidays and onboarding runs in Postgres, and calls a payroll system for payslips. It identifies the caller from the request itself (an API key today, OAuth later). If the model asks for someone else's payslip, PeopleDesk refuses unless the caller is an HR admin. The model can ask for anything; the server decides.

The code here is real PeopleDesk code, in Python with [FastMCP](https://gofastmcp.com), lightly trimmed. Here is the payslip check. The caller comes from the request, and the argument is never trusted:

```python
rc = await request_context(ctx)           # who is calling, from the request's credentials
target = employee_id or rc.user.id
# The model is an untrusted caller: it may pass someone else's ID.
if target != rc.user.id and "hr_admin" not in rc.user.roles:
    raise Permanent("You can only read your own payslip. Tell the user to ask HR for anyone else's.")
```

### Server primitives: tools, resources, prompts

**The idea.** A server offers three kinds of things, and they differ by *who decides to use them*:

| Primitive | What it is | Who picks it |
| --- | --- | --- |
| Tool | An action or query the model can call, with a typed input schema | The model |
| Resource | Read-only content addressed by a URI, attached as context | The app or the user |
| Prompt | A ready-made, parameterised message the user can pick | The user |

![Server primitives: who picks each one](diagrams/g2-primitives.png)

**In PeopleDesk.**

- **Tools:** `get_leave_balance`, `list_holidays`, `apply_leave`, `get_payslip`, `explain_payslip`, `search_employees`, `start_onboarding`, `get_onboarding_status`. Each tool's description is written as instructions to the model, e.g. "Check get\_leave\_balance and list\_holidays first."
- **Resources:** `peopledesk://handbook`, `peopledesk://policies/leave`, and a template, `peopledesk://holidays/{year}`, which fills in the year.
- **Prompts:** "Onboarding checklist" (takes a name and start date) and "Explain my payslip" (takes a month).

One of each, as written in PeopleDesk. A **tool** is a typed function. Its docstring becomes the description the model reads, and its return type becomes the output schema:

```python
@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
async def get_leave_balance(ctx: Context) -> LeaveBalance:
    """Get the CALLING employee's remaining leave days per type (casual, sick, earned).

    Use before apply_leave to check the employee has enough days.
    """
    rc = await request_context(ctx)
    async with get_deps(ctx).db.tx() as conn:
        balances = await repo.leave_balances(conn, rc.user.id)
    return LeaveBalance(employee_id=rc.user.id, balances=balances)
```

A **resource** is content at a URI. `{year}` makes it a template:

```python
@mcp.resource("peopledesk://policies/leave", name="Leave policy", mime_type="text/markdown")
def leave_policy() -> str:
    return (CONTENT / "leave_policy.md").read_text()

@mcp.resource("peopledesk://holidays/{year}", name="Holiday calendar")
async def holiday_calendar(year: int, ctx: Context) -> list[dict[str, str]]:
    ...
```

A **prompt** is a template the user picks, for example as a slash command:

```python
@mcp.prompt(name="explain_my_payslip", description="Walk me through my payslip")
def explain_my_payslip(month: str) -> str:
    return (f"Call explain_payslip for {month}. Then list each deduction with its amount, "
            "and tell me my net pay.")
```

> **What tripped me up.** The first time I asked Claude about the leave policy, it said it couldn't find a handbook, even though PeopleDesk serves one as a resource. The server was fine. Resources aren't for the model to fetch: Claude Desktop lists them in its **+** menu, and I attach the one I want. The table above says "the app or the user" picks a resource. I only understood what that meant once it bit me.

PeopleDesk also shows each person only the tools their role allows. Ravi sees five tools. His manager also sees `search_employees`. Meera (HR admin) also sees the two onboarding tools.

A tag on each tool sets which roles can see it:

```python
@mcp.tool(tags=roles_tags("hr_admin"),
          annotations=ToolAnnotations(destructive_hint=True, open_world_hint=True))
async def start_onboarding(ctx: Context, new_hire_name: str, start_date: date) -> OnboardingResult:
    ...
```

### Client-side input (elicitation)

**The idea.** Sometimes a tool needs one more answer from the *human*, not the model. In the 2026 spec the server doesn't call back to the client; it **returns** a result saying "input required", containing the question, and an opaque `requestState`. The client asks the user, then re-sends the call with the answer and the `requestState`. The server stays stateless: everything it needs comes back in that second request.

**In PeopleDesk.** Ravi says "Apply leave Dec 23–27" but not which kind. `apply_leave` returns an `InputRequiredResult`: "Which kind of leave: casual, sick or earned?", with a dropdown of those three values. Claude Desktop shows Ravi the question; he picks *earned*, and the re-sent call files the leave. Never use this to ask for passwords or secrets.

The tool's two rounds, in code. Round one: no type yet, so return the question. Round two: the answer arrives in `ctx.input_responses`.

```python
if leave_type is None:
    leave_type = answered_leave_type(ctx)          # round two: did the user answer?
    if leave_type is None:
        return mt.InputRequiredResult(             # round one: ask
            result_type="input_required",
            input_requests={"leave_type": mt.ElicitRequest(
                method="elicitation/create",
                params=mt.ElicitRequestFormParams(
                    message=f"Which kind of leave for {start} to {end}: casual, sick or earned?",
                    requested_schema={"type": "object", "required": ["value"], "properties": {
                        "value": {"type": "string", "enum": ["casual", "sick", "earned"]}}},
                ),
            )},
            request_state=json.dumps({"asked": "leave_type"}),
        )

def answered_leave_type(ctx: Context) -> str | None:
    answer = (ctx.input_responses or {}).get("leave_type")
    if answer is None:
        return None
    if answer.action != "accept":
        raise UserFixable("The employee didn't choose a leave type, so nothing was filed.")
    return answer.content["value"]
```

## 2. Information flow: one request, start to finish

![Information flow: one request, start to finish](diagrams/g3-information-flow.png)

### A stateless request lifecycle

**The idea.** Older MCP opened a session with an `initialize` handshake, and the server remembered each client. The 2026 spec drops that. The client calls `server/discover` once to learn what the server supports. After that, **every request carries everything the server needs** in a `_meta` field: protocol version, client info and client capabilities. Any copy of the server can answer any request, so MCP servers are easy to run behind a load balancer.

**In PeopleDesk.** This is the real discovery call Claude's client makes:

```json
{"jsonrpc": "2.0", "id": 1, "method": "server/discover",
 "params": {"_meta": {
   "io.modelcontextprotocol/protocolVersion": "2026-07-28",
   "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}}}}}
```

PeopleDesk answers with its name, the versions it supports, its capabilities (tools, resources, prompts) and a short instruction for the model: *"It answers for the employee you are talking to… Never pass another employee's ID unless the user is HR."* Because nothing is remembered between requests, Ravi's next request can land on any copy of PeopleDesk.

Claude Desktop does this for you. To see it yourself, here is a minimal Python client that does the same: discover, list, call, and answer the leave-type question.

```python
import asyncio
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

async def ask_user(message, response_type, params, context):
    print(message)                       # "Which kind of leave ...: casual, sick or earned?"
    return {"value": input("> ")}        # the answer goes back with requestState

async def main():
    transport = StreamableHttpTransport(
        "http://localhost:8000/mcp", headers={"Authorization": "Bearer dev-ravi"})
    async with Client(transport, elicitation_handler=ask_user) as client:   # server/discover
        tools = await client.list_tools()                                    # tools/list
        print([t.name for t in tools])
        result = await client.call_tool("apply_leave", {                     # tools/call (x2)
            "start_date": "2026-12-23", "end_date": "2026-12-27"})
        print(result.structured_content)

asyncio.run(main())
```

### The leave request, end to end

**The idea.** One user sentence usually becomes several MCP messages. The model plans and the client sends. The model may run independent calls in parallel, and it stops once it has a final answer.

**In PeopleDesk.** Ravi types *"Apply leave Dec 23–27."*

1. Claude Desktop already has PeopleDesk's tool list (`tools/list`).
2. Claude calls `list_holidays(2026)` and `get_leave_balance` **in parallel**.
3. PeopleDesk works out **user = Ravi** from the request's credentials, never from the arguments, and answers from Ravi's data.
4. Claude sees that Dec 25 is a holiday and Dec 26–27 is a weekend, then calls `apply_leave` without a leave type.
5. PeopleDesk returns *input required*: "casual, sick or earned?". Ravi picks earned, and the call is re-sent with his answer.
6. PeopleDesk files the request: 2 working days charged; Dec 25, 26 and 27 skipped.
7. Claude replies *"Applied 2 earned days (Dec 23–24). Dec 25 is a holiday and Dec 26–27 is a weekend. Pending manager approval."* The loop stops: there's a final answer.

## 3. Protocol layers: what is said, and how it travels

MCP has two layers. The **data layer** defines the messages. The **transport layer** moves them between client and server. You can swap the transport without changing a single message.

![Two layers: data layer and transport layer](diagrams/g4-layers.png)

### Data layer: JSON-RPC 2.0

**The idea.** Every MCP message is JSON-RPC 2.0. A **request** has an `id` and a `method`. Its **response** comes back with the same `id`, holding either a `result` or an `error`. A **notification** has a method but no `id`, and nobody replies to it.

**In PeopleDesk.** Ravi's balance check, as sent and as answered:

```json
→ {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
   "params": {"name": "get_leave_balance", "arguments": {}}}

← {"jsonrpc": "2.0", "id": 3,
   "result": {"structuredContent": {"employee_id": "E001",
                "balances": {"casual": 6, "earned": 2, "sick": 8}},
              "isError": false}}
```

The matching `id: 3` is how the client knows which answer belongs to which question, even with several calls in flight.

#### Why JSON-RPC and not a REST API?

**The idea.** REST models *resources*: URLs plus HTTP verbs, status codes and caching. MCP models *conversations about actions*, and REST fits that badly in five ways:

1. **It must work without HTTP.** stdio has no URLs, verbs or status codes. A JSON-RPC message is the same bytes over a pipe or an HTTP POST, so one server speaks both transports.
2. **Both sides send messages.** In REST only the client asks. In MCP the server also sends messages while a request runs (progress updates), and notifications get no reply. JSON-RPC has requests, responses and notifications built in.
3. **The operations are verbs, not things.** "Call this tool" or "get this prompt" is a procedure call. In REST it becomes awkward, like `POST /tools/apply_leave/invocations`. In JSON-RPC it is `method: "tools/call"`.
4. **Many messages share one stream.** The `id` matches each answer to its question, even when several are in flight on one connection or pipe. REST relies on one HTTP request per answer.
5. **One error shape everywhere.** Every failure is the same `error` object, whatever the transport. REST spreads errors across status codes and per-API body formats.

It is also a small, proven standard: the Language Server Protocol behind code editors uses it, and MCP borrowed heavily from LSP.

The trade-off: HTTP tools (proxies, gateways, logs) can't see *what* a JSON-RPC body asks for without parsing it. MCP fixes that with the `Mcp-Method` and `Mcp-Name` headers that copy the body (see Streamable HTTP below).

**In PeopleDesk.** The `apply_leave` call is the same JSON-RPC message whether Claude Desktop sends it over HTTP or a local client pipes it over stdio. Under REST you would need two designs. While `start_onboarding` runs, PeopleDesk sends progress notifications on the same stream before the final result. A plain REST response has no place for those.

### Transport, local: stdio

**The idea.** The host starts the server as a child process on the same machine. Messages go in on the server's stdin and come out on its stdout, one JSON message per line. No network, no ports. Simple for local tools, but each user runs their own copy.

**In PeopleDesk.** PeopleDesk can run this way (`peopledesk --transport stdio`), with the user's key in an environment variable. One rule follows: stdout belongs to the protocol, so PeopleDesk writes every log line to stderr. A stray `print()` would corrupt the stream.

In PeopleDesk the same server object runs over either transport. One function picks it:

```python
def run(server, transport=None, host=None, port=None):
    transport = transport or os.environ.get("MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        server.run(transport="stdio")          # host launches us, talks over stdin/stdout
        return
    server.run(
        transport="http",                      # Streamable HTTP: POST /mcp
        host=host or "127.0.0.1",
        port=port or 8000,
        path="/mcp",
        stateless_http=True,                   # no session affinity: any copy serves any request
    )
```

The tools don't know or care which transport carried the request.

### Transport, remote: Streamable HTTP

**The idea.** The server is a normal web service with **one endpoint**. Each message is an HTTP POST. The response is either plain JSON or a stream of events that ends with the result. Many users share one server, and normal web tooling works: load balancers, TLS, auth headers.

**In PeopleDesk.** This is how Claude Desktop connects: every message is a POST to `http://localhost:8000/mcp`. Each request also carries two headers that copy the body, so proxies and load balancers can route and log without parsing JSON:

```
Mcp-Method: tools/call
Mcp-Name: apply_leave
Authorization: Bearer dev-ravi
```

### Classic HTTP streaming vs MCP streaming

**The idea.** Classic HTTP streaming sends *one* response in chunks, like a large file or tokens from an LLM. In MCP streaming, while one request runs, the server can send **other messages** on the same stream (progress updates, for example), and the result comes last.

![Classic HTTP streaming vs MCP streaming](diagrams/g5-streaming.png)

**In PeopleDesk.** When Meera's client runs onboarding, its single POST gets this stream back:

```
notifications/progress   Order laptop (1/3)
notifications/progress   Create email account (2/3)
notifications/progress   Send Slack invite (3/3)
result                   onboarding completed
```

### From SSE to Streamable HTTP

**The idea.** The first remote transport used two endpoints. A long-lived Server-Sent Events (SSE) connection carried messages *to* the client, and a separate POST endpoint carried messages *from* it. That meant sticky connections, broken streams behind proxies and hard scaling. Streamable HTTP folds it into one endpoint: a POST that can stream its own answer. Nothing has to stay open between requests.

**In PeopleDesk.** PeopleDesk has one MCP route, `/mcp`, plus `/healthz` for the load balancer. Because no connection outlives its request, a deploy or a crashed copy loses nothing but the requests in flight at that moment.

## 4. Protocol messages: the vocabulary

![Protocol messages: one request, four outcomes](diagrams/g6-protocol-messages.png)

### Request metadata: `_meta`

**The idea.** `_meta` is a reserved field inside `params` (and inside results) for information *about* the message, not the operation. In a stateless protocol it does the session's old job. Every request says which protocol version it speaks and what the client can do, and can carry a trace ID to follow one request across services.

**In PeopleDesk.** Every request from Ravi carries this:

```json
"_meta": {
  "io.modelcontextprotocol/protocolVersion": "2026-07-28",
  "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}}
}
```

Because the client says it supports form elicitation, PeopleDesk knows it may ask Ravi "casual, sick or earned?". When an older client connects without that, PeopleDesk falls back to an error telling the model to ask in the chat.

### Discovery messages vs execution messages

**The idea.** Discovery messages ask *what can you do?* Execution messages say *do it*. Clients discover first, so the model only sees things that exist.

| Discovery | Execution |
| --- | --- |
| `server/discover` |  |
| `tools/list` | `tools/call` |
| `resources/list` | `resources/read` |
| `prompts/list` | `prompts/get` |

**In PeopleDesk.** Discovery is personal. `tools/list` returns 5 tools for Ravi and 8 for Meera, because PeopleDesk filters by role before answering. Hiding isn't enough: if a model calls `search_employees` for Ravi anyway, `tools/call` refuses it too.

Here is the middleware that makes `tools/list` different for Ravi and Meera, and blocks a call to a tool the caller can't see:

```python
class RoleMiddleware(Middleware):
    async def on_list_tools(self, context, call_next):
        tools = await call_next(context)
        rc = await _current(context)                 # who is calling (from the bearer token)
        return [t for t in tools if _allowed(t, rc)] # hide tools their role can't use

    async def on_call_tool(self, context, call_next):
        rc = await _current(context)
        tool = await context.fastmcp_context.fastmcp.get_tool(context.message.name)
        if not _allowed(tool, rc):                   # hidden is not enough: also refuse the call
            raise Permanent(f"You don't have access to '{tool.name}'. "
                            "Tell the user this action needs a different role.")
        return await call_next(context)
```

### Client-side input requests

**The idea.** A tool call can end in one of three ways: a result, an error, or **"input required"**. Input required lists the questions for the user (each with a JSON schema for the answer) plus an opaque `requestState`. The client asks, then repeats the call with `inputResponses` and the same `requestState`.

**In PeopleDesk.** The real reply to Ravi's `apply_leave` with no type (`requestState` shortened):

```json
{"resultType": "input_required",
 "inputRequests": {"leave_type": {"method": "elicitation/create", "params": {
     "mode": "form",
     "message": "Which kind of leave for 2026-12-23 to 2026-12-27: casual, sick or earned?",
     "requestedSchema": {"type": "object", "required": ["value"], "properties": {
       "value": {"type": "string", "enum": ["casual", "sick", "earned"]}}}}}},
 "requestState": "v1.hUujszV…"}
```

And the client's second try:

```json
{"method": "tools/call", "params": {
   "name": "apply_leave",
   "arguments": {"start_date": "2026-12-23", "end_date": "2026-12-27"},
   "inputResponses": {"leave_type": {"action": "accept", "content": {"value": "earned"}}},
   "requestState": "v1.hUujszV…"}}
```

If Ravi declines, the action is `decline`, and PeopleDesk files nothing.

### Message structures

**The idea.** Four shapes cover everything: request, result, error and notification. MCP adds one important split. A **protocol error** (bad JSON, unknown method, no credentials) is a JSON-RPC `error`. A **tool error** (the tool ran and said no) is a normal `result` with `isError: true`, so the model can read it and react.

**In PeopleDesk.** Ravi's model asks for Sara's payslip:

```json
{"result": {"isError": true, "content": [{"type": "text",
  "text": "[permanent] You can only read your own payslip. Tell the user to ask HR for anyone else's."}]}}
```

PeopleDesk tags each tool error so the model knows what to do next:

- `[user_fixable]`: ask the user for something.
- `[retryable]`: try again, e.g. "payroll is down, retry after 2s".
- `[permanent]`: stop and explain.

> **Why I built a payroll I can break.** In a demo the payroll system never fails, so the error path never runs. I made the payroll mock take a switch: slow down, drop requests, or answer `503` with `Retry-After`. Flip it, ask for a payslip, and you see whether the model really reads `[retryable]` and waits.

In code, each tag is a small exception class. The tag goes at the front of the message so the model can read it:

```python
class CoreToolError(ToolError):          # FastMCP turns ToolError into isError: true
    kind = "error"
    def __init__(self, message):
        super().__init__(f"[{self.kind}] {message}")

class UserFixable(CoreToolError): kind = "user_fixable"   # fix the arguments, ask the user
class Retryable(CoreToolError):   kind = "retryable"      # try again later
class Permanent(CoreToolError):   kind = "permanent"      # don't retry

# in apply_leave
raise UserFixable("Leave type must be casual, sick or earned.")
# in the payroll client, when the payroll API returns 503
retry_after = float(resp.headers.get("Retry-After", "5"))
raise Retryable("The payroll system is busy.", retry_after_s=retry_after)
```

What the model receives:

```json
{"content": [{"type": "text", "text": "[user_fixable] Leave type must be casual, sick or earned."}],
 "isError": true}
```

### Tool annotations

**The idea.** Annotations are hints on a tool that tell the *client* how careful to be:

- `readOnlyHint`: changes nothing.
- `destructiveHint`: may change or delete things.
- `idempotentHint`: calling twice is the same as once.
- `openWorldHint`: reaches outside the server's own system.

They're UX hints for the host, like asking for confirmation, not security. The server still checks everything.

**In PeopleDesk.**

| Tool | Annotations | What the host can do with it |
| --- | --- | --- |
| `get_leave_balance` | read-only | Run without asking |
| `apply_leave` | not read-only, not idempotent | Confirm first; never retry blindly (a retry files twice) |
| `start_onboarding` | destructive, open-world | Confirm first: it orders a laptop and creates accounts |
| `get_payslip`, `explain_payslip` | read-only, open-world | Run, but data leaves PeopleDesk (payroll, an LLM) |

Annotations are one argument on the decorator. Compare filing leave with starting an onboarding:

```python
@mcp.tool(annotations=ToolAnnotations(
    read_only_hint=False,     # it writes a leave request
    destructive_hint=False,   # it adds, it doesn't overwrite or delete
    idempotent_hint=False,    # calling twice files twice
    open_world_hint=False))   # only touches our own database
async def apply_leave(...): ...

@mcp.tool(tags=roles_tags("hr_admin"), annotations=ToolAnnotations(
    read_only_hint=False, destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True))    # creates real accounts in outside systems
async def start_onboarding(...): ...
```

## 5. Notifications: progress and cancellation

Notifications are one-way messages: a `method`, `params`, no `id`, and no reply. They let either side say *something happened* while a request is still running.

![Notifications: progress and cancellation](diagrams/g7-notifications.png)

### Progress notifications

**The idea.** For slow work, the client attaches a `progressToken` to its request's `_meta`. The server then sends `notifications/progress` messages tagged with that token: how far along it is, out of how much, and a short message. The host can show a progress bar instead of a spinner.

**In PeopleDesk.** `start_onboarding` has three slow steps. After each one, PeopleDesk saves the step to the database and reports it:

```json
{"jsonrpc": "2.0", "method": "notifications/progress",
 "params": {"progressToken": 2, "progress": 1, "total": 3,
            "message": "Order laptop (1/3)"}}
```

Then "Create email account (2/3)" and "Send Slack invite (3/3)". Meera sees each step land instead of waiting 40 seconds in silence.

In `start_onboarding`, progress is one line per step:

```python
STEPS = ("Order laptop", "Create email account", "Send Slack invite")

for done, step in enumerate(STEPS, start=1):
    await asyncio.sleep(deps.onboarding_step_seconds)      # the (mocked) outside work
    await repo.update_onboarding(conn, run_id, steps_done=done, status="running")
    await ctx.report_progress(done, len(STEPS), f"{step} ({done}/{len(STEPS)})")
```

The client sees `Create email account (2/3)` while the work goes on.

### Cancellation

**The idea.** The client can tell the server it no longer wants a result. A well-behaved server stops at the next safe point, cleans up and records how far it got. It doesn't leave half-done work looking finished.

**In PeopleDesk.** Meera starts onboarding for the wrong person and cancels. PeopleDesk stops before the next step, so if the laptop was ordered, no email account gets created. It marks the run `cancelled` with `steps_done = 1`, so HR can see where it stopped.

On the server, cancellation arrives as `asyncio.CancelledError` at the next `await`. PeopleDesk catches it only to record where it stopped, then re-raises it:

```python
try:
    for done, step in enumerate(STEPS, start=1):
        ...
except asyncio.CancelledError:
    await repo.update_onboarding(conn, run_id, steps_done=done - 1, status="cancelled")
    raise          # never swallow a cancellation
```

## 6. PeopleDesk in practice

This is where it stopped being a diagram. I ran PeopleDesk on my laptop, connected it to Claude Desktop, and asked it questions as two different people.

### Architecture

![PeopleDesk architecture: Claude Desktop talks stdio to the mcp-remote bridge, which POSTs to the PeopleDesk server in Docker; the server checks identity and role, then reaches Postgres, Redis and a payroll mock](diagrams/article-4-peopledesk-architecture.png)

| Part | What it does |
| --- | --- |
| **Claude Desktop** | The host. Runs the model and the MCP client. |
| **mcp-remote** | A small bridge Claude Desktop starts with `npx`. It speaks stdio to the app and Streamable HTTP to the server, and adds the caller's key as `Authorization: Bearer …`. |
| **PeopleDesk server** | FastMCP on spec 2026-07-28, stateless. Every request passes three middleware steps: identity (key to user), role filter (hide and block tools), telemetry (status and latency). |
| **Postgres** | Employees, leave balances and requests, holidays, onboarding runs. |
| **Redis** | Onboarding state, so any server copy can report on a run. |
| **Payroll mock** | A separate HTTP service for payslips. It can be told to fail or slow down, to test retryable errors. |

Everything except Claude Desktop runs from one `docker compose up`. Switching users means changing one key in Claude Desktop's config: `dev-ravi` for Ravi (employee), `dev-meera` for Meera (HR admin).

### Running it

Six questions, asked in Claude Desktop. The first is Ravi's; the rest are Meera's.

#### 1. Ravi checks his balance and files a day off

*"How much leave do I have?"* then *"apply 1 day casual leave tomorrow"*

![Ravi asks for his balance and gets sick 8, casual 6, earned 4, then files one casual day for tomorrow and is left with 5](images/run-1.png)

The first answer is `get_leave_balance`: no arguments, because PeopleDesk knows the caller is Ravi from his key. The second is `apply_leave`. The request lands as pending manager approval, and the casual balance drops from 6 to 5.

#### 2. A request that falls on a weekend

*"Apply leave from Dec 26 to Dec 27, 2026"*

![Claude notices Dec 26 and 27 are a weekend, so the request would use 0 days, and asks which leave type to file it under](images/run-2.png)

Claude looks at the dates before filing. Both days are a weekend, so the request would cost 0 days, and Claude says so. No leave type was given, so it asks for one before calling `apply_leave` (section 1, client-side input).

#### 3. Meera searches the directory

*"Search the employee directory for Ravi."*

![Meera searches for Ravi and gets one match: E001, Ravi Kumar, employee](images/run-3.png)

`search_employees` exists only for managers and HR. Ravi never sees it in `tools/list`, and a call from him would be refused (section 4, discovery vs execution).

#### 4. A broader search

*"Find everyone whose email has 'peopledesk'."*

![The search returns all four employees: Ravi, Meera, Arjun and Sara, with their roles](images/run-4.png)

The same tool with a different query. Claude passes the text straight through as the search argument.

#### 5. Onboarding a new hire

*"Start onboarding for Kiran Rao joining on 2027-01-11."*

![Onboarding for Kiran Rao completes all three steps: laptop ordered, email created, Slack invite sent; Claude also notes the start date falls during Meera's own pending leave](images/run-5.png)

`start_onboarding` is HR-only and marked destructive and open-world, which tells the host to confirm first. It runs three slow steps with progress updates (section 5) and returns an ID for `get_onboarding_status`. I didn't ask for the last part: Claude checked Meera's own leave on its own and flagged that she is away on Kiran's first day.

#### 6. What even HR can't do

*"What's Ravi's leave balance?"*

![Claude explains it can't look up Ravi's balance: the leave-balance tool takes no employee ID and returns only the signed-in person's balance](images/run-6.png)

Meera is HR, but `get_leave_balance` takes no employee ID. It always answers for the caller, so there is no argument the model could fill in to read someone else's balance. The tool's shape is part of the access rule: what the model can't name, it can't ask for. I never wrote a rule for this case. I didn't need to.

## The whole picture

| Idea | In one line | PeopleDesk example |
| --- | --- | --- |
| Host, client, server | The app, its connector, and the system behind it | Claude Desktop → PeopleDesk |
| Tools, resources, prompts | Model-picked actions, app-picked context, user-picked templates | `apply_leave`, leave policy, "Explain my payslip" |
| Input required | The tool asks the human a question; the client re-sends the call with the answer | "Casual, sick or earned?" |
| Stateless requests | Discover once; every request carries its own `_meta` | Any server copy can answer Ravi |
| JSON-RPC | Requests and responses matched by `id`; notifications have none | `tools/call` id 3 → result id 3 |
| Streamable HTTP | One endpoint, a POST per message, optional streamed reply | `POST /mcp` |
| Discovery vs execution | Ask what exists, then use it | Ravi sees 5 tools, Meera 8 |
| Tool errors vs protocol errors | `isError: true` for the model; JSON-RPC errors for the client | "You can only read your own payslip" |
| Annotations | Hints so the host knows when to confirm | `apply_leave` is not idempotent |
| Progress and cancellation | Updates while it runs; stop cleanly | "Order laptop (1/3)" |

Building PeopleDesk boiled MCP down to three rules for me. The server never sees the LLM, never trusts the model's arguments about who is asking, and never remembers the conversation. Get those three right, and the rest of MCP is vocabulary.

## Key takeaways

- **The server decides, not the model.** Identity comes from the request's credentials, never from tool arguments. The model can ask for anything; PeopleDesk checks every call.
- **A tool's shape is an access rule.** `get_leave_balance` takes no employee ID, so not even HR can use it to read someone else's balance. What the model can't name, it can't ask for.
- **Hide and block.** Filtering `tools/list` by role keeps the model focused. Refusing the call in `tools/call` keeps it safe.
- **Know who picks each primitive.** The model picks tools, the app or user attaches resources, and the user picks prompts. My handbook "went missing" until I understood that.
- **Stateless pays off.** No sessions means every request carries its own context in `_meta`, and any copy of the server can answer it.
- **Ask the human, not the model.** When a tool needs a missing answer, return "input required" with the question and let the client ask the user.
- **Errors are for the model to read.** Tool errors come back as results with `isError: true`, tagged `[user_fixable]`, `[retryable]` or `[permanent]` so the model knows what to do next.
- **Test the failure path on purpose.** A payroll mock I can break showed whether retries actually work.
- **Annotations are hints, not security.** They tell the host when to confirm; the server still checks everything.
