# Lv2 MCP 서버 — 메모장

학습 목표: **MCP 서버 한 개를 처음부터 끝까지 손으로 만들어 본다.**

## 이 서버가 하는 일

`add_memo / list_memos / delete_memo` 세 도구를 stdio 로 노출합니다.
Claude Desktop, Claude Code 같은 MCP 클라이언트가 이 서버에 붙으면
대화 중에 "메모 좀 적어줘", "전에 적은 메모 보여줘" 같은 요청을 처리할 수 있습니다.

저장소는 단순화를 위해 `~/.memo-server/memos.json` 하나입니다.

## 폴더 구조

```
lv2-mcp-server/
├── pyproject.toml      # 의존성 정의 (mcp[cli], pytest)
├── README.md           # 이 문서
├── server.py           # MCP 서버 본체 (~120줄, 한 파일)
└── test_server.py      # BDD 한국어 테스트
```

## 설치

```bash
cd lv2-mcp-server
uv sync
```

## 테스트 실행 (가장 먼저 해야 할 것)

```bash
uv run pytest -v
```

테스트가 통과해야 비즈니스 로직이 정상이라는 뜻입니다.

## 서버 실행 — 두 가지 방법

### 1) MCP Inspector 로 직접 호출 (학습용 권장)

```bash
uv run mcp dev server.py
```

브라우저에서 도구 목록과 호출 결과를 눈으로 확인할 수 있습니다.

### 2) Claude Code 에 등록해서 실제로 써보기

Claude Code 설정에 다음 MCP 서버를 추가합니다:

```bash
claude mcp add memo-server -- uv --directory /Users/naseunghoo/project/case-study/test/lv2-mcp-server run python server.py
```

등록 후 Claude Code 안에서 "메모에 X 적어줘" 같은 자연어로 호출됩니다.

## 다음 단계

- **Lv3 MCP 클라이언트**: 이 서버에 직접 JSON-RPC 로 붙는 파이썬 클라이언트를 만든다.
- **Lv4 A2A 서버**: 이 메모장 능력을 다른 에이전트에게 노출하는 A2A 엔드포인트.
