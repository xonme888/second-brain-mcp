# Lv4 A2A 메모 도우미 에이전트

학습 목표: **A2A 가 HTTP + JSON-RPC + Agent Card 라는 것을 손으로 만들어 본다.**
그리고 **에이전트가 자기 능력을 MCP 도구로부터 빌려 쓰는** 표준 패턴을 본다.

## 한 장 다이어그램

```
[A2A 클라이언트]
      │ HTTP + JSON-RPC 2.0
      │ (message/send, tasks/get)
      ▼
[memo-agent (이 폴더)]
      │ MCP / stdio
      │ (tools/call)
      ▼
[Lv2 memo-server]
      │
      ▼
~/.memo-server/memos.json
```

세 계층이 맞물려 돌아갑니다. **A2A 표면 ↔ MCP 내부**.

## 폴더 구조

```
lv4-a2a-server/
├── pyproject.toml
├── README.md
├── agent.py          # FastAPI A2A 서버 + 내장 MCP 클라이언트 (~250줄)
├── raw_client.py     # httpx 로 raw HTTP+JSON-RPC 시연 (~110줄)
└── test_agent.py     # FastAPI TestClient + 한국어 BDD (~120줄)
```

## 사전 조건

이웃 디렉토리 `../lv2-mcp-server/` 가 존재하고 `uv sync` 가 끝나 있어야 합니다.

## 실행

```bash
cd lv4-a2a-server
uv sync
```

### A. 테스트 (가장 먼저)

```bash
uv run pytest -v
```
→ TestClient 가 lifespan 을 자동 시작하므로 외부 서버 없이 통과해야 합니다.

### B. 에이전트 띄우기 (실제 HTTP 서버)

```bash
uv run python agent.py
```
→ `http://127.0.0.1:8001` 에서 listen.

### C. 다른 터미널에서 raw 클라이언트

```bash
cd lv4-a2a-server
uv run python raw_client.py
```
→ 6단계 메시지가 `>>> CLIENT → AGENT`, `<<< AGENT → CLIENT` 로 출력됩니다.

### D. curl 로 직접 (이게 진짜 학습 효과 큽니다)

```bash
# Agent Card 디스커버리
curl -s http://127.0.0.1:8001/.well-known/agent-card.json | jq

# 메모 추가
curl -s -X POST http://127.0.0.1:8001/ \
  -H 'Content-Type: application/json' \
  -d '{
    "jsonrpc": "2.0", "id": 1, "method": "message/send",
    "params": {
      "message": {
        "role": "user",
        "parts": [{"kind": "data", "data": {"skill": "add_memo", "content": "curl 로 직접 호출"}}],
        "messageId": "abc-123",
        "kind": "message"
      }
    }
  }' | jq
```

## MCP ↔ A2A 한 표 비교

| 항목 | Lv2/Lv3 (MCP) | Lv4 (A2A) |
|------|--------------|-----------|
| 전송 | stdio | HTTP |
| 디스커버리 | `tools/list` | `GET /.well-known/agent-card.json` |
| 호출 | `tools/call {name, arguments}` | `message/send {message: {parts: [...]}}` |
| 단위 | 함수 호출 (1회) | 작업 (Task, 상태 추적) |
| 호출자 | LLM 클라이언트 | 다른 에이전트 |
| 둘 다 | **JSON-RPC 2.0** | **JSON-RPC 2.0** |

골격이 같다는 점이 핵심입니다.

## 실패를 보면서 배우기

`raw_client.py` 의 STEP 5(잘못된 skill), STEP 6(잘못된 method) 가 일부러 실패를
보여줍니다. JSON-RPC 표준 에러 코드 (-32601 메서드 없음, -32603 내부 에러) 와
A2A 의 Task `status.state = "failed"` 두 종류가 어떻게 다른지 비교해 보세요.

## 다음 단계 — Lv5

A2A 클라이언트(=오케스트레이터 에이전트)가 이 에이전트를 부르면서
**자기도 또 다른 MCP 도구**를 같이 쓰는 구조. 그러면 큰 그림이 닫힙니다:

```
[Orchestrator Agent]
   ├─ A2A → memo-agent (이 Lv4)
   └─ MCP → 다른 도구 (예: 일정 관리, 날짜 계산)
```
