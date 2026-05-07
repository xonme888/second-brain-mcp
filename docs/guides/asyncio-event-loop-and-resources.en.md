# asyncio event loop and resource lifecycle — a common trap

> Material here is based on a real bug we hit while building this repo's
> `main_mcp_facade.py`. The lesson is small but consequential, and worth knowing
> if you build your own MCP server (or any async service that holds external
> connections).

---

## 1. One-line summary

> **Every asyncio resource is bound to "the event loop where it was first awaited."**
> Using the same resource on a different loop is undefined behavior and *will* break.

---

## 2. What is an event loop, again

`asyncio` runs many coroutines on a **single thread** by interleaving them. The
scheduler that does this interleaving is "the event loop."

```
┌─────────────── Event Loop ───────────────┐
│                                          │
│  coroutine A runs → await … → yields     │
│  coroutine B runs → await … → yields     │
│  coroutine A runs again (await done) → done│
│  coroutine B runs again → done           │
│                                          │
│  Owns:                                   │
│   - open sockets                         │
│   - registered timers                    │
│   - in-flight futures / tasks            │
│   - callback queue                       │
└──────────────────────────────────────────┘
```

These resources are **attached to a specific loop instance**. When the loop is
closed, they go with it.

---

## 3. `asyncio.run()` creates a *new* loop every time

```python
import asyncio

async def task():
    return "result"

asyncio.run(task())  # loop #1: create → run → close
asyncio.run(task())  # loop #2: create → run → close
```

Each `asyncio.run()` call **creates a new event loop, runs the coroutine to completion,
and closes the loop.** Nothing is shared between calls — clean isolation.

That's fine for simple scripts. It becomes a trap when **stateful external resources**
need to span multiple calls.

---

## 4. The actual bug we hit

`main_mcp_facade.py`, before the fix:

```python
def _build_mcp_server() -> FastMCP:
    settings = FacadeSettings()

    # ① created in sync context — not bound to any loop yet
    http_client = httpx.AsyncClient(timeout=30.0)

    capture_bridge = build_capture_bridge(settings=settings, http_client=http_client)
    recall_bridge  = build_recall_bridge( settings=settings, http_client=http_client)

    # ② loop #1 created → discover() runs → loop #1 closes
    asyncio.run(capture_bridge.discover())

    # ③ loop #2 created → discover() runs → loop #2 closes
    asyncio.run(recall_bridge.discover())

    mcp = FastMCP("second-brain")
    # … register tools …
    return mcp


def main():
    mcp = _build_mcp_server()
    # ④ loop #3 created → handles MCP stdio (tool calls happen here)
    mcp.run()
```

### What actually happens

| Step | Event | httpx connection pool state |
|----|----|----|
| ① | Sync code. `AsyncClient()` constructor only — no HTTP connection yet | empty |
| ② | Inside loop #1, first HTTP request fires. TCP socket to `localhost:8003` opens. Response received. Socket goes into the **connection pool** (for reuse). **Loop #1 closes.** | 1 TCP socket, with read/write callbacks **registered to the now-closed loop #1** |
| ③ | Inside loop #2, second HTTP request fires. httpx tries to grab the existing socket from the pool. But that socket belongs to closed loop #1 → `RuntimeError: ... event loop is closed` | (broken) |
| ④ | `mcp.run()` starts loop #3. User calls a tool, which tries to use the same client on yet another loop → same error | (broken) |

### The key sentence

> **Constructing `httpx.AsyncClient` in sync context is fine. But the moment its first
> async call happens, the client's connection pool gets pinned to that loop. Once
> that loop closes, the client is effectively broken.**

---

## 5. Why "don't break isolation" matters

From Python's own docs:

> Asynchronous I/O sockets, transports, and other resources are tied to a specific
> event loop. Reusing them across loops is undefined behavior.

"Undefined behavior" means: works if you're lucky, hangs or RuntimeErrors if you're not.
**Code that depends on luck doesn't belong in production.**

---

## 6. The right pattern — all async work in one loop

```python
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from mcp.server.fastmcp import FastMCP


# Module-level state, populated by lifespan
class _State:
    capture: A2AToMcpBridge | None = None
    http: httpx.AsyncClient | None = None


_state = _State()


@asynccontextmanager
async def _lifespan(server: FastMCP) -> AsyncIterator[None]:
    """Runs at server startup/shutdown — inside the same loop as `mcp.run()`."""
    # startup
    _state.http = httpx.AsyncClient(timeout=30.0)
    _state.capture = build_capture_bridge(http_client=_state.http)
    await _state.capture.discover()      # ← same loop

    yield                                # ← server processes tool calls

    # shutdown
    await _state.http.aclose()           # ← same loop


mcp = FastMCP("second-brain", lifespan=_lifespan)


@mcp.tool()
async def capture_text(text: str) -> dict:
    """Tool calls run on the same loop too — `_state.capture` is safe to use."""
    return await _state.capture.invoke_tool(
        tool_name="capture",
        arguments={"source_kind": "markdown", "raw_payload": {"text": text}},
    )


def main() -> None:
    mcp.run()        # creates the loop once. lifespan + every tool call happens inside.
```

### What changed

- `asyncio.run()` is gone — `mcp.run()` creates the loop once.
- `httpx.AsyncClient`'s first call (`discover()`) happens inside mcp's loop. All later
  tool calls share that loop, so the connection pool is reused safely.
- `aclose()` happens after `yield` — no leaks.

---

## 7. Same pattern in FastAPI

This lifespan pattern is exactly the same shape as FastAPI's lifespan:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup
    app.state.driver = make_neo4j_driver(...)
    yield
    # shutdown
    await app.state.driver.close()

app = FastAPI(lifespan=lifespan)
```

`apps/second_brain/src/second_brain/main_capture.py` in this repo uses exactly this
pattern. **Whenever an async entry point holds external resources, lifespan is the answer.**

---

## 8. Why `asyncio.get_event_loop()` is also a smell

You'll see this in older code:

```python
loop = asyncio.get_event_loop()  # in older Python: returns or creates a loop
loop.run_until_complete(task())
```

Since Python 3.10 this is deprecated. In 3.12 it emits `DeprecationWarning` if no loop
is running; in 3.14 it will raise.

**In modern Python (3.11+):**
- One `asyncio.run(main())` at the entry point, or a framework manages the loop.
- Everywhere else, you're inside a loop already — just `await`.
- If you find yourself "needing to grab the loop" — usually a design smell.

---

## 9. One-page checklist

When building an async entry point:

- [ ] Call `asyncio.run()` **exactly once** at the entry point.
- [ ] Create external resources (httpx clients, DB drivers, Neo4j AsyncDriver, …) inside
      `lifespan` and clean them up there.
- [ ] First use of each resource happens **before** `lifespan`'s `yield` (startup phase).
- [ ] Explicit `close()` / `aclose()` happens **after** `yield` (shutdown phase).
- [ ] Never call `asyncio.run()` or `asyncio.get_event_loop()` inside a tool / route
      handler — you're already in a loop.
- [ ] `AsyncClient()` constructor in sync context is fine (it's lazy, doesn't bind yet).
      But the moment you `asyncio.run(...)` to use it, you've pinned it to that loop.

---

## 10. How this repo applies it

- `main_capture.py` / `main_recall.py` — FastAPI lifespan starts/cleans Neo4j driver and
  others.
- `main_mcp_facade.py` — FastMCP lifespan does the same for the bridge (this guide's case).
- `composition.py` — `asynccontextmanager` ties adapter assembly and cleanup into one shape
  that every entry point reuses.

All three look the same on purpose. Learn the pattern once, apply it to every async entry
point you write.
