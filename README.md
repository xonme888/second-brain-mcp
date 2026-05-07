# second-brain-mcp

> A reference implementation for **MCP + A2A** based knowledge systems in Python.
> Build your own self-hosted Second Brain — or just learn how MCP and A2A fit together.

[한국어 README](./README.ko.md) · [Architecture (TRD)](./docs/trd/001-mcp-a2a-orchestrator-foundation.md) · [Product spec (PRD)](./docs/prd/draft/003-second-brain-orchestrator.md)

---

## What is this?

A working end-to-end system that captures notes / web articles / YouTube videos, extracts knowledge with LLMs, builds a typed knowledge graph in Neo4j, and surfaces it back through spaced-repetition recall — all callable from **Claude Code via MCP** or a **local CLI**.

It's also a **learning resource** — the codebase is structured as a 4-step climb (`lv2` → `lv5`) that walks you through MCP, then A2A, then how to combine both into a real orchestrator. Then the production-grade implementation lives in `apps/`.

## Why look at this?

If you're learning **MCP** (Model Context Protocol) or **A2A** (Agent-to-Agent), most examples online are toy single-tool servers. This one shows:

- A real orchestrator pattern (1 capture, 1 recall, MCP facade in front)
- Hexagonal architecture with strict dependency direction (domain has zero framework imports)
- Sensitivity-based LLM routing (private content stays on local Ollama, public goes to OpenAI)
- Real adapters for OpenAI, Ollama, Neo4j, Chroma, Obsidian — all swappable behind Ports
- 185 tests with Korean test names following Given-When-Then
- Bug-driven learning docs (e.g. an asyncio event-loop pitfall guide based on a real bug that hit this codebase)

## Architecture (one diagram)

```mermaid
flowchart TB
    subgraph Inputs["Input"]
        CC["Claude Code (natural language)"]
        CLI["Local CLI (sb)"]
    end

    subgraph Facade["MCP Facade (stdio)"]
        FAC["A2AToMcpBridge<br/>(forces sensitivity=public)"]
    end

    subgraph A2A["A2A servers (HTTP)"]
        CAP["Capture Orchestrator :8003"]
        REC["Recall Orchestrator :8004"]
    end

    subgraph Tools["MCP tools + LLM Routing"]
        T["text-extract / classifier / embedding /<br/>vector-search / graph / srs / obsidian-export"]
        ROUTER["LLMRouter<br/>(public → OpenAI<br/>private → Ollama)"]
    end

    subgraph Storage["Storage"]
        N4J[("Neo4j<br/>typed edges")]
        CHR[("Chroma<br/>vectors")]
        VLT[("Obsidian vault<br/>public only")]
    end

    CC --> FAC
    CLI --> CAP
    FAC --> CAP
    FAC --> REC
    CAP --> T
    REC --> T
    T --> ROUTER
    T --> N4J
    T --> CHR
    T -."public only".-> VLT
```

Three stories are happening at once:

1. **MCP wraps A2A** — Claude Code sees normal MCP tools (`capture_text`, `recall_today`, etc.) but each one bridges to an A2A `message/send` call. This is the closing piece of the lv2~lv5 progression: lv4 was *A2A wraps MCP*, this facade is *MCP wraps A2A*.
2. **Sensitivity routing** — every LLM/embedding request carries `sensitivity: public | private`. The router never lets `private` reach an external API. This is enforced by tests (zero external HTTP calls assertion).
3. **Same skeleton, different domain** — there are two archived PRDs (refund customer service, newcomer church onboarding) showing the same MCP+A2A pattern in unrelated domains. This is the codebase's portfolio claim: the architecture generalizes.

## Quick start

You'll need:
- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- Docker (for Neo4j + Ollama)
- An OpenAI API key

```bash
git clone https://github.com/<you>/second-brain-mcp.git
cd second-brain-mcp

# 1. Install dependencies
uv sync --all-extras

# 2. Bring up Neo4j + Ollama (with model pull, one-time)
docker compose up -d
docker compose exec ollama ollama pull llama3.2:3b
docker compose exec ollama ollama pull mxbai-embed-large

# 3. Configure
cp env.example .env
# Edit .env — at minimum SECONDBRAIN_OPENAI_API_KEY

# 4. Run the two A2A servers (separate terminals)
uv run --directory apps/second_brain python -m second_brain.main_capture
uv run --directory apps/second_brain python -m second_brain.main_recall

# 5. Capture something via CLI
uv run --directory apps/second_brain sb capture-public --text "Confirmation bias is the tendency to seek information that confirms existing beliefs."

# 6. Or register the MCP server with Claude Code
claude mcp add second-brain -- \
  uv --directory $(pwd)/apps/second_brain run python -m second_brain.main_mcp_facade

# Then in Claude Code, ask in natural language:
#   "Capture this note: ..."
#   "Show me today's recall cards"
```

Verify:

```bash
# Check the graph in Neo4j Browser → http://localhost:7474
#   Login: neo4j / secondbrain-local-only
#   Query: MATCH (n)-[r]-(m) RETURN n, r, m LIMIT 50
```

## Learning path

If you're here primarily to learn the patterns, follow this reading order:

| Step | What you read | What you get |
|---|---|---|
| 1 | [`lv2-mcp-server/`](./lv2-mcp-server/) | Build a single-file MCP server from scratch (~120 lines) |
| 2 | [`lv3-mcp-client/`](./lv3-mcp-client/) | See raw JSON-RPC over stdio (`raw_client.py`), then the official SDK doing the same thing |
| 3 | [`lv4-a2a-server/`](./lv4-a2a-server/) | A2A is HTTP+JSON-RPC+AgentCard. Same JSON-RPC skeleton as MCP. Build an A2A agent that wraps an MCP server (so it's both an A2A server *and* an MCP client) |
| 4 | [`lv5-orchestrator/`](./lv5-orchestrator/) | One agent that's simultaneously an A2A server, an A2A client, and an MCP client — the orchestrator pattern |
| 5 | [`apps/shared/`](./apps/shared/) | Production-grade boilerplate: factories for MCP servers / A2A servers / MCP-to-A2A bridges, sensitivity-aware LLM/embedding routers |
| 6 | [`apps/second_brain/`](./apps/second_brain/) | A full domain implementation built on top of `apps/shared` |
| 7 | [`docs/guides/client-server-and-agentcard.md`](./docs/guides/client-server-and-agentcard.md) | Why "a process can be both client and server" is the same idea everywhere, and why `AgentCard.skills` is *not* the same as `tools/list` |
| 8 | [`docs/guides/asyncio-event-loop-and-resources.md`](./docs/guides/asyncio-event-loop-and-resources.md) | A real bug story about `asyncio.run()` + `httpx.AsyncClient` + FastMCP `lifespan`. Pitfall worth knowing if you build your own MCP server |

## Repository layout

```
second-brain-mcp/
├── lv2-mcp-server/         # learning step 1: a single-file MCP server
├── lv3-mcp-client/         # learning step 2: raw JSON-RPC + SDK clients
├── lv4-a2a-server/         # learning step 3: A2A wraps MCP
├── lv5-orchestrator/       # learning step 4: combine A2A + MCP in one process
├── apps/
│   ├── shared/             # reusable foundation (Settings, Ports, A2A/MCP boilerplate, LLM/Embedding routers, Neo4j/Chroma/Obsidian adapters)
│   └── second_brain/       # the actual Second Brain domain (entities, services, A2A servers, MCP facade, CLI)
├── docs/
│   ├── prd/draft/003-...   # active product spec (Second Brain)
│   ├── prd/archive/        # 001 (refund CS), 002 (church onboarding) — kept as proof the same architecture applies to other domains
│   ├── trd/001-...         # technical design — Hexagonal layout, Port catalog, boilerplate, dependencies
│   └── guides/             # learning docs: client/server intuition, asyncio event-loop pitfalls
├── docker-compose.yml      # Neo4j + Ollama
├── env.example             # all environment variables (copy to .env)
└── README.ko.md            # 한국어 README (mirrors this file)
```

## Tests

```bash
# Run everything (185 tests, ~6 seconds total)
uv run --directory apps/shared --extra test pytest
uv run --directory apps/second_brain --extra test pytest
```

All tests run **without any external services** — they use mocks (`httpx.MockTransport`), in-memory adapters, and FastAPI `TestClient`. Real OpenAI / Neo4j / Ollama calls only happen when you actually run the system.

Test names are in Korean (`Test_sensitivity_분기` etc.) — readable from the pytest output even if you don't speak Korean.

## Status

Tagged as a **learning + reference** project. It's complete enough to use daily for personal knowledge management, but it's not trying to compete with Obsidian / Logseq / Mem on UX. There's no UI; capture happens via Claude Code or the `sb` CLI; the graph is browsed in Neo4j Browser.

| Working | Stubbed / not yet |
|---|---|
| Capture: text / web / YouTube | UI (Streamlit / web frontend) |
| LLM classification + summarization (OpenAI) | Card persistence (currently in-memory — survives only while A2A servers run) |
| Typed-edge classification (IS_A / EXTENDS / CONTRADICTS / TAUGHT_BY / RELATED) | Recall evaluation via LLM (currently keyword match) |
| Sensitivity routing (public → OpenAI, private → Ollama) | Mobile / desktop apps |
| Obsidian export (public cards only, sensitivity-gated) | Multi-user / auth |
| Neo4j (typed edges) + Chroma (vectors) | |
| Claude Code via MCP | |
| Local CLI (`sb`) | |

## License

[MIT](./LICENSE) — Victor

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md). The code style is Korean docstrings + Hexagonal dependency direction + Given-When-Then tests with Korean names. Patches that follow these conventions are very welcome.
