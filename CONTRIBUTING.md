# Contributing

Thanks for looking at this project. Patches are welcome — keep them small, follow the conventions below, and tests will tell you if you're on track.

## Setup

```bash
uv sync --all-extras
```

That's it. All tests run without external services (Neo4j / Ollama / OpenAI etc.) — they use mocks and in-memory adapters.

## Running tests

```bash
uv run --directory apps/shared --extra test pytest
uv run --directory apps/second_brain --extra test pytest
```

Both should pass on a fresh clone.

## Code conventions

These conventions are non-negotiable in this codebase. Patches that ignore them will be asked to redo:

1. **Docstrings in Korean.** Every class / function has a docstring describing **what** it does in plain Korean (not just what its name says — explain conditions, invariants, side effects). See [`docs/guides/asyncio-event-loop-and-resources.md`](./docs/guides/asyncio-event-loop-and-resources.md) for the style — explanatory, not just labels.
2. **Hexagonal dependency direction.** `domain/` modules import only stdlib + other `domain/` modules. They never import `httpx`, `mcp`, `neo4j`, `chromadb`, `fastapi`, `pydantic`, or any other framework / SDK. Adapters live in `infrastructure/` and `presentation/`.
3. **Type annotations on every public function.** Parameters and return types both. Use `from __future__ import annotations` at the top of every module.
4. **Settings via `pydantic-settings`.** Never `os.getenv(...)` or `python-dotenv` directly. Subclass `shared.settings.BaseAppSettings` with an `env_prefix` per domain.
5. **Test names in Korean, Given-When-Then structure.** `class Test_무엇무엇:` containing `def test_무엇이_어떻게_동작한다(...)`. Output stays readable in pytest verbose mode.
6. **No `Co-Authored-By: Claude` lines** in commit messages.

## Project structure

Quick map (more in [`docs/trd/001-mcp-a2a-orchestrator-foundation.md`](./docs/trd/001-mcp-a2a-orchestrator-foundation.md)):

- `lv2-mcp-server/` ~ `lv5-orchestrator/` — frozen learning material. Don't change these.
- `apps/shared/` — reusable foundation (Settings, Ports, A2A/MCP boilerplate, LLM/Embedding routers, real adapters).
- `apps/second_brain/` — the Second Brain domain (entities, services, A2A servers, MCP facade, CLI).
- `docs/` — PRD / TRD / guides.

## Pull request flow

1. Open an issue describing what you want to change (especially for design changes).
2. Fork, branch, commit. Small commits with Korean or English messages — both fine.
3. Make sure both test suites pass.
4. Open a PR. Reference the issue.

## What's a good first PR

Look in the README's "Stubbed / not yet" table. Each row is a real, scoped piece of work:

- Card persistence to SQLite (replace `InMemoryCardRepository`)
- Recall evaluation via LLM (replace the keyword-match `_evaluator` in `composition.py`)
- Streamlit / Gradio UI for browsing the graph
- Real Anthropic LLM client wired into `composition.py` as an alternative to OpenAI

These are all meaningful contributions and unblock real users.

## Questions

Open an issue. Korean or English both fine.
