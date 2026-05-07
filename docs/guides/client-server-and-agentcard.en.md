# `client` / `server` and the role of `AgentCard`

> Two things that trip people up the most when they first read the lv2~lv5 learning code:
> 1. "Wait, a single process is both a client and a server?"
> 2. "Why does `AgentCard.skills` exist when MCP already has `tools/list`?"

This guide is the answer.

---

## 1. `client` and `server` are *roles*, not identities

A single process can hold **multiple roles at the same time**. The lv2 → lv5 progression
in this repo is exactly that — each step adds one more role to the same process.

| Lv | Process identity | A2A server | A2A client | MCP server | MCP client |
|----|---|---|---|---|---|
| **Lv2** memo-server | pure MCP server | × | × | ✅ | × |
| **Lv3** raw/sdk_client | pure MCP client (educational) | × | × | × | ✅ |
| **Lv4** memo-agent | "A2A on the outside, MCP on the inside" | ✅ (8001) | × | × | ✅ (calls Lv2) |
| **Lv5** orchestrator | "the hub that combines both" | ✅ (8002) | ✅ (calls Lv4) | × | ✅ (calls clock-server) |

### Restaurant analogy

`lv4-a2a-server/agent.py` is named "server" but it's also a client.

- **From the outside**: it's a "shop" (server) that takes HTTP requests.
- **From the inside**: it's a "customer" (client) that orders from an MCP server over stdio.

A restaurant is a shop to walk-in customers and a customer to its wholesalers. A single
process plays different roles depending on which direction you look.

### Where it shows up in code

`lv4-a2a-server/agent.py`:

```python
# A2A server role — receives HTTP via FastAPI
app = FastAPI(title="memo-agent (Lv4 A2A)", lifespan=lifespan)

@app.post("/")
async def jsonrpc(request: Request) -> JSONResponse: ...

# MCP client role — calls Lv2 over stdio from the same process
async with stdio_client(MCP_PARAMS) as (read, write):
    async with ClientSession(read, write) as session:
        await session.initialize()
        state.mcp = session
```

Two roles in one file. This is the normal state of confusion you should expect.

---

## 2. Why `AgentCard.skills` is *not* the same as MCP `tools/list`

This is the most confusing bit, and the answer is: **different audience, different protocol**.

|              | MCP `tools/list` | A2A `AgentCard.skills` |
|--------------|------------------|--------------------|
| **Audience**     | LLM (Claude, GPT, etc.) | Other agents |
| **Protocol** | MCP / stdio      | A2A / HTTP         |
| **Call shape**| `tools/call {name, arguments}` | `message/send {parts: [...]}` |
| **Response unit**| `CallToolResult` (one shot) | `Task` (state-tracked) |
| **Advertised by**| Lv2 memo-server  | Lv4 memo-agent     |

**Lv4's MCP `add_memo` and `AgentCard.skills[id="add_memo"]` happen to share a name but
they're different contracts.**

- MCP `add_memo`: receives `{"content": "..."}` over stdio, returns a result dict synchronously
- A2A `add_memo` skill: receives
  `{"parts":[{"kind":"data","data":{"skill":"add_memo","content":"..."}}]}` over HTTP,
  returns a **Task object** (with state, history, artifacts)

### Lv5 makes the difference unambiguous

Lv5's skills are **not** 1:1 with MCP tools:

| Lv5 skill (advertised in AgentCard) | What it actually does inside |
|---|---|
| `add_dated_memo` | MCP `get_today` + A2A `add_memo` **composed** |
| `summary` | A2A `list_memos` + MCP `get_now` **composed** |

So `AgentCard.skills` is not a copy of MCP tools. It's:

1. **The public contract** — outside agents shouldn't know there are MCP servers inside (encapsulation)
2. **A composition surface** — one skill can be made of many tools
3. **A different shape** — Task units, `examples`, tags, `inputModes`/`outputModes`, A2A metadata

---

## 3. Full flow diagram

```mermaid
flowchart TB
    EXT["External caller (human / agent)"]

    subgraph Lv5["Lv5 Orchestrator [A2A server :8002]"]
        L5C["AgentCard.skills = [add_dated_memo, summary]<br/>(advertises composed capabilities)"]
        L5A["① MCP client role<br/>call_tool('get_today')<br/>→ '2026-05-07'"]
        L5B["② A2A client role<br/>POST message/send<br/>{skill:'add_memo',<br/>content:'[2026-05-07]…'}"]
    end

    subgraph Lv2Clock["clock-server [MCP server]"]
        CLK["tools = [get_today, get_now]"]
    end

    subgraph Lv4["Lv4 memo-agent [A2A server :8001]"]
        L4C["AgentCard.skills = [add_memo, list_memos, delete_memo]"]
        L4M["MCP client role internally:<br/>call_tool('add_memo', {...})"]
    end

    subgraph Lv2Memo["Lv2 memo-server [MCP server]"]
        MEMO["tools = [add_memo, list_memos, delete_memo]"]
    end

    STORE[("~/.memo-server/memos.json")]

    EXT -- "A2A / HTTP+JSON-RPC :8002<br/>POST / message/send {skill: 'add_dated_memo', ...}" --> L5C
    L5C --> L5A
    L5C --> L5B
    L5A -- "MCP / stdio" --> CLK
    L5B -- "A2A / HTTP :8001" --> L4C
    L4C --> L4M
    L4M -- "MCP / stdio" --> MEMO
    MEMO --> STORE
```

---

## 4. Protocol transitions inside one call

A single `add_dated_memo` call hops protocols multiple times:

```mermaid
sequenceDiagram
    actor User
    participant L5 as Lv5
    participant CLK as clock-server
    participant L4 as Lv4
    participant L2 as Lv2

    User->>L5: A2A: message/send {skill:"add_dated_memo", text:"meeting"} (HTTP)
    L5->>CLK: MCP: tools/call get_today (stdio)
    CLK-->>L5: "2026-05-07"
    L5->>L4: A2A: message/send {skill:"add_memo", content:"[2026-05-07] meeting"} (HTTP)
    L4->>L2: MCP: tools/call add_memo (stdio)
    Note over L2: writes to ~/.memo-server/memos.json
    L2-->>L4: Task(completed)
    L4-->>L5: A2A response
    L5-->>User: A2A response
```

Same JSON-RPC 2.0 envelope throughout. What changes is **the transport (stdio ↔ HTTP)**
and **the method namespace (`tools/*` ↔ `message/*`, `tasks/*`)**.

That's what Lv3's README means by "the skeleton is the same."

---

## 5. One-line summary

- **client / server**: the same process can take walk-in customers through one door (A2A HTTP)
  while ordering from suppliers through another (MCP stdio). **Different audience, different
  protocol.**
- **`AgentCard` ≠ MCP `tools/list`**: AgentCard is *the public contract advertised to the A2A
  world*; MCP tools are *the local capabilities the process consumes internally*. They might
  look 1:1 at first (Lv4) but as soon as composition happens (Lv5), they clearly diverge.
