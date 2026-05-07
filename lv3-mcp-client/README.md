# Lv3 MCP 클라이언트

학습 목표: **MCP 프로토콜이 stdio 위에서 실제로 어떻게 생겼는지 눈으로 본다.**

## 두 가지 클라이언트

| 파일 | 무엇을 보여주나 | 줄 수 |
|------|---------------|-------|
| `raw_client.py` | **JSON-RPC 메시지를 손으로 만들어** 보내고 응답을 그대로 출력 | ~130 |
| `sdk_client.py` | 공식 `mcp.ClientSession` 으로 같은 일을 우아하게 | ~60 |

같은 시나리오(initialize → list_tools → add_memo → list_memos)를 두 방식으로 수행합니다.
**raw → sdk 순서로 읽으세요.** 그래야 SDK 가 무엇을 자동화해주는지 보입니다.

## 사전 조건

이웃 디렉토리 `../lv2-mcp-server/` 가 존재하고 `uv sync` 가 끝나 있어야 합니다.

## 실행

```bash
cd lv3-mcp-client
uv sync

# 1) raw — JSON-RPC 메시지를 눈으로 본다
uv run python raw_client.py

# 2) SDK — 같은 일을 짧은 코드로
uv run python sdk_client.py

# 3) 테스트 — 핸드셰이크/디스커버리 검증
uv run pytest -v
```

## raw_client.py 가 출력하는 6단계

```
STEP 1. initialize             — 클라이언트/서버 자기소개와 버전 합의
STEP 2. notifications/initialized  — "준비됐어" 알림 (응답 없음)
STEP 3. tools/list             — 도구 카탈로그 받기
STEP 4. tools/call (add_memo)  — 도구 호출
STEP 5. tools/call (list_memos) — 결과 확인
STEP 6. 연결 종료
```

각 메시지가 `>>> CLIENT → SERVER` / `<<< SERVER → CLIENT` 로 표시됩니다.

## 이걸 이해하면 A2A 가 쉬워지는 이유

- MCP = JSON-RPC + stdio + `tools/*` 메서드
- A2A = JSON-RPC + HTTP + `tasks/*` 메서드 + Agent Card 디스커버리

**프로토콜 골격이 같습니다.** 이 자리에서 raw 메시지를 한 번 봐두면 A2A 의
"task/send", "task/get" 도 같은 패턴으로 즉시 이해됩니다.

## 다음 단계

- **Lv4 A2A 서버**: 메모장 능력을 다른 에이전트에게 노출하는 HTTP 엔드포인트
- 또는: Lv2 보강 (MCP Resource 추가)
