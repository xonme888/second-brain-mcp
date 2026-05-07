# Lv5 Orchestrator — A2A + MCP 결합

학습 목표: **한 에이전트가 동시에 A2A 서버이면서 A2A 클라이언트이고 MCP 클라이언트가 되는** 모습을 손으로 만들어 본다.
이게 실무 멀티에이전트 시스템의 표준 패턴입니다.

## 한 장 다이어그램

```
[외부 호출자 (사용자/다른 에이전트)]
           │ A2A (HTTP+JSON-RPC, 8002)
           ▼
   ┌──────────────────────────────────────────────┐
   │  Lv5 Orchestrator (이 폴더)                  │
   │   - A2A 서버: message/send, tasks/get       │
   │   - 두 개의 외부 도구를 결합하는 흐름        │
   │     · MCP 클라이언트 → clock-server          │
   │     · A2A 클라이언트 → Lv4 memo-agent        │
   └──────────────────────────────────────────────┘
        │                          │
        │ MCP/stdio                │ A2A/HTTP (8001)
        ▼                          ▼
  [clock-server]           [Lv4 memo-agent]
   (같은 폴더)                    │
                                  │ MCP/stdio
                                  ▼
                          [Lv2 memo-server]
                                  │
                                  ▼
                       ~/.memo-server/memos.json
```

**한 호출이 내부에서 두 프로토콜로 펼쳐집니다.**

## 폴더 구조

```
lv5-orchestrator/
├── pyproject.toml
├── README.md
├── clock_server.py        # 작은 MCP 서버 — get_today / get_now (~30줄)
├── orchestrator.py        # FastAPI A2A 서버 + MCP/A2A 클라이언트 (~290줄)
├── raw_client.py          # 오케스트레이터를 외부에서 두드리기 (~80줄)
└── test_orchestrator.py   # 한국어 BDD (call_memo_agent monkeypatch)
```

## Skill 두 개

| skill | 입력 | 내부에서 일어나는 일 |
|-------|------|------------------|
| `add_dated_memo` | `{text}` | (1) MCP `get_today` → "2026-05-07" → (2) A2A `add_memo` 로 `"[2026-05-07] {text}"` 저장 |
| `summary` | (없음) | (1) A2A `list_memos` → 전체 → (2) MCP `get_now` → 현재 시각과 함께 total/latest 3 반환 |

## 사전 조건

- 이웃 `../lv2-mcp-server/` 가 `uv sync` 완료 (memo-agent 가 부른다)
- 이웃 `../lv4-a2a-server/` 가 `uv sync` 완료
- 이 폴더에서 `uv sync` 완료

## 실행 (3 터미널)

```bash
# Terminal 1 — Lv4 memo-agent (포트 8001)
cd lv4-a2a-server
uv run python agent.py

# Terminal 2 — Lv5 Orchestrator (포트 8002)
cd lv5-orchestrator
uv run python orchestrator.py

# Terminal 3 — raw client 로 오케스트레이터 호출
cd lv5-orchestrator
uv run python raw_client.py
```

또는 curl 한 줄:

```bash
curl -s -X POST http://127.0.0.1:8002/ \
  -H 'Content-Type: application/json' \
  -d '{
    "jsonrpc": "2.0", "id": 1, "method": "message/send",
    "params": {
      "message": {
        "role": "user",
        "parts": [{"kind": "data", "data": {"skill": "add_dated_memo", "text": "Lv5 완성"}}],
        "messageId": "x", "kind": "message"
      }
    }
  }' | jq
```

## 테스트

```bash
uv run pytest -v
```
- `call_memo_agent` 만 monkeypatch (Lv4 가 떠있지 않아도 통과)
- `clock-server` 는 lifespan 이 진짜로 띄움 → MCP 통합도 함께 검증

## 큰 그림 — 무엇이 닫혔나

| 레벨 | 대상 | 누가 누구를 부르나 |
|-----|------|------------------|
| Lv2 | MCP 서버 | (서버) |
| Lv3 | MCP 클라이언트 | LLM/사람 → MCP 서버 |
| Lv4 | A2A 에이전트 | 에이전트 → MCP 도구 |
| **Lv5** | **오케스트레이터** | **에이전트 → A2A 에이전트 + MCP 도구 (결합)** |

이 패턴이 그대로 확장됩니다:
- 더 많은 MCP 도구 추가 → 오케스트레이터가 풍부해짐
- 더 많은 A2A 에이전트와 협업 → 멀티 에이전트 시스템
- LLM 을 라우팅에 끼우면 → 자연어로 위 모든 것 트리거

## 그 다음 — 실무에서 만나는 주제 (Lv6+)

여기서부터는 학습용 프로젝트라기보다 실무 영역:

- **에이전트 신원 (Agent Identity)** — DID 기반 ID, mTLS, JWT
- **에이전트 결제 (Agent Payments)** — x402, 사용량 기반 정산
- **검증 가능한 행동 (Verifiable Actions)** — receipt, attestation
- **LLM 라우팅** — 자연어 → skill 자동 디스패치
- **스트리밍/푸시** — `message/stream`, `tasks/pushNotificationConfig/set`
- **관측 가능성** — 분산 추적, 작업 상태 모니터링
