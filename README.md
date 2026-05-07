# second-brain-mcp

> Python 으로 만든 **MCP + A2A** 기반 지식 시스템 reference implementation.
> 자기 자신만의 self-hosted 세컨드 브레인을 만들거나, MCP 와 A2A 가 어떻게 결합되는지 학습용으로.

[English README](./README.en.md) · [학습 가이드](./docs/guides/) · [Lv2~Lv5 walkthroughs](#학습-경로)

---

## 한 줄

휘발되는 학습을 자동으로 누적·연결·회상하는 개인용 세컨드 브레인. 같은 MCP+A2A 골격이 세 도메인(환불 자동화, 교회 새신자 케어, 세컨드 브레인) 에 모두 적용되는 reference architecture.

---

## 디렉토리 구조

```
case-study/test/
├── lv2-mcp-server/, lv3-mcp-client/, lv4-a2a-server/, lv5-orchestrator/
│   └── 학습 자료 (동결)
├── docs/
│   └── guides/  (학습 가이드 — 한국어 + 영어)
├── apps/
│   ├── shared/              # 공유 토대 (Settings, Logging, Port, A2A/MCP boilerplate, LLM/Embedding 라우터, Neo4j/Obsidian/Chroma 인프라)
│   └── second_brain/        # 도메인 (엔티티, 어댑터, A2A 서버, MCP Facade, CLI)
├── docker-compose.yml       # Neo4j + Ollama
├── env.example              # 환경변수 템플릿
├── pyproject.toml           # uv workspace 루트
└── README.md
```

## 빠른 시작

### 1. 의존성 설치

```bash
uv sync --all-extras
```

### 2. 환경변수 설정

```bash
cp env.example .env
# .env 를 열어 SECONDBRAIN_ANTHROPIC_API_KEY, SECONDBRAIN_OPENAI_API_KEY 등 채움
```

### 3. 인프라 기동 (Neo4j + Ollama)

```bash
docker compose up -d

# 첫 실행 시 Ollama 모델 pull (한 번만)
docker compose exec ollama ollama pull llama3.2:3b
docker compose exec ollama ollama pull mxbai-embed-large
```

### 4. A2A 서버 두 개 기동 (각자 다른 터미널)

```bash
# 터미널 1 — capture orchestrator (포트 8003)
uv run --directory apps/second_brain python -m second_brain.main_capture

# 터미널 2 — recall orchestrator (포트 8004)
uv run --directory apps/second_brain python -m second_brain.main_recall
```

### 5. CLI 또는 Claude Code 로 사용

```bash
# CLI — private 캡처 (Claude Code 우회)
uv run --directory apps/second_brain sb capture-private --text "오늘의 묵상"

# CLI — public 캡처 (테스트/스크립트)
uv run --directory apps/second_brain sb capture-public --text "확증편향 메모"

# CLI — 회상
uv run --directory apps/second_brain sb recall today
uv run --directory apps/second_brain sb recall answer --card-id c-xxx --answer "정답입니다"
```

```bash
# Claude Code 등록 — 이후 자연어로 호출 가능
claude mcp add second-brain -- \
  uv --directory /Users/me/project/case-study/test/apps/second_brain run \
  python -m second_brain.main_mcp_facade
```

## 학습 경로

본 코드베이스는 **MCP / A2A 패턴을 4단계로 쌓아 올린 학습 자료** 이기도 합니다. 처음 보시는 분은 이 순서로:

| 단계 | 디렉토리 | 무엇을 배우나 |
|---|---|---|
| 1 | [`lv2-mcp-server/`](./lv2-mcp-server/) | MCP 서버를 한 파일로 처음부터 끝까지 (~120줄) |
| 2 | [`lv3-mcp-client/`](./lv3-mcp-client/) | stdio 위 raw JSON-RPC 메시지를 직접 보고, SDK 가 그 위에 무엇을 자동화하는지 비교 |
| 3 | [`lv4-a2a-server/`](./lv4-a2a-server/) | A2A 도 결국 HTTP+JSON-RPC+AgentCard. MCP 와 같은 골격. A2A 서버이면서 동시에 MCP 클라이언트인 한 프로세스 |
| 4 | [`lv5-orchestrator/`](./lv5-orchestrator/) | 한 에이전트가 동시에 A2A 서버 + A2A 클라이언트 + MCP 클라이언트 — 오케스트레이터 패턴 |
| 5 | [`apps/shared/`](./apps/shared/) | 실전 토대 — MCP 서버/A2A 서버/MCP↔A2A 브릿지 팩토리, sensitivity-aware LLM/Embedding 라우터 |
| 6 | [`apps/second_brain/`](./apps/second_brain/) | 위 토대 위의 실제 도메인 구현 |
| 7 | [`docs/guides/client-server-and-agentcard.md`](./docs/guides/client-server-and-agentcard.md) | "한 프로세스가 client + server" 가 같은 통찰이라는 점, AgentCard.skills 가 MCP tools/list 와 다른 이유 |
| 8 | [`docs/guides/asyncio-event-loop-and-resources.md`](./docs/guides/asyncio-event-loop-and-resources.md) | asyncio 이벤트 루프 + httpx + FastMCP lifespan 의 함정 — 본 프로젝트 실제 버그 사례 |

## 테스트 실행

```bash
# 공유 토대 (110 테스트)
uv run --directory apps/shared --extra test pytest

# 세컨드 브레인 (75 테스트)
uv run --directory apps/second_brain --extra test pytest
```

`SECONDBRAIN_MODE=fake` 환경변수로 외부 의존 없이 가짜 어댑터로 부팅 가능 (개발/테스트 용).

## 핵심 안전 정책

- **민감 콘텐츠 보호**: `sensitivity=private` 입력은 외부 LLM (Anthropic) /
  외부 임베딩 API 로 절대 흐르지 않는다. LLMRouter / EmbeddingRouter 가
  로컬 Ollama / 로컬 임베더로 강제 분기.
- **Obsidian export 게이트**: private 카드는 vault 디렉토리에 절대 export
  되지 않는다 (어댑터 진입 첫 줄 가드).
- **Claude Code 입력은 public 강제**: MCP Facade 가 들어오는 sensitivity
  인자를 무조건 "public" 으로 덮어쓴다. private 콘텐츠는 별도 로컬 CLI
  (`sb capture-private`) 로만 받아야 한다.

## 구현 진행 현황

### 토대 (apps/shared)
- [x] F1 워크스페이스 + Settings/Logging
- [x] F2 도메인 공통 값 타입 + Generic Port Protocol
- [x] F3 LLM/Embedding Router (sensitivity 분기) + 진짜 어댑터 (Anthropic/Ollama/OpenAI)
- [x] F4 InMemoryVectorStore + ChromaVectorStore + Neo4j 인프라 (settings/queries/driver)
- [x] F5 Obsidian export (MarkdownVault / Noop)
- [x] F6 A2A boilerplate + MCP Facade 엔진

### 도메인 (apps/second_brain)
- [x] SB-M1 도메인 엔티티 + 인메모리 어댑터 + Capture 서비스
- [x] SB-M3 Capture Orchestrator A2A 서버
- [x] SB-M4 Obsidian export 캡처 흐름 통합
- [x] SB-M5 Recall Orchestrator + recall-agent
- [x] SB-M5.5 MCP Facade — Claude Code 입력 경로
- [x] **진짜 어댑터**: Neo4jKnowledgeGraphAdapter, WebClipAdapter, YoutubeTranscriptAdapter
- [x] **진입점**: main_capture / main_recall / main_mcp_facade / sb CLI
- [x] **Docker Compose**: Neo4j + Ollama

전체 162 테스트 통과 (apps/shared 101 + apps/second_brain 61).

## 도커로 띄우는 인프라

`docker-compose.yml` 가 두 서비스를 띄운다:

| 서비스 | 포트 | 용도 |
|--------|----|----|
| `neo4j` | 7474 (Browser), 7687 (Bolt) | 지식 그래프 마스터 (typed edges) |
| `ollama` | 11434 | 로컬 LLM + 로컬 임베딩 (private 콘텐츠 라우팅 대상) |

데이터는 `./.docker-data/{neo4j,ollama}` 에 영속. 깔끔히 지우려면 그 디렉토리만 삭제.

## 후속 작업 후보

- 진짜 LLM 분류기/큐레이터 (현재는 키워드 휴리스틱 더미)
- Card / SRS 의 SQLite 영속 (현재 인메모리)
- Neo4j 통합 테스트 (testcontainers)
- 그래프 시각화 dump (networkx → graphviz)
- `sb recall` 의 cron / 데스크톱 알림 통합

## License

[MIT](./LICENSE) — xonme888

## Contributing

[CONTRIBUTING.md](./CONTRIBUTING.md) 참조. 코드 컨벤션은 한국어 docstring + Hexagonal 의존성 방향 + 한글 테스트명 (Given-When-Then). 이 컨벤션을 따른 PR 환영합니다.
