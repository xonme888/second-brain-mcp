# client/server 개념과 AgentCard 의 역할

> Lv2 ~ Lv5 학습 프로젝트에서 가장 자주 헷갈리는 두 지점을 정리한다.
> 1. "client 와 server 가 한 프로세스에 같이 있다는 게 무슨 말인가"
> 2. "AgentCard 의 skills 가 왜 MCP tools 와 또 따로 있나"

---

## 1. client/server 는 "역할(role)" 이지 "신분" 이 아니다

한 프로세스는 **동시에 여러 역할**을 가질 수 있다. Lv2 → Lv5 는 점점 더 많은
역할이 한 프로세스에 겹쳐지는 과정이다.

| Lv | 프로세스 정체 | A2A 서버 | A2A 클라이언트 | MCP 서버 | MCP 클라이언트 |
|----|-------------|---------|--------------|---------|-------------|
| **Lv2** memo-server | 순수 MCP 서버 | × | × | ✅ | × |
| **Lv3** raw/sdk_client | 학습용 MCP 클라이언트 | × | × | × | ✅ |
| **Lv4** memo-agent | "껍데기는 A2A, 속은 MCP" | ✅ (8001) | × | × | ✅ (Lv2 호출) |
| **Lv5** orchestrator | "양쪽 다 합치는 허브" | ✅ (8002) | ✅ (Lv4 호출) | × | ✅ (clock-server 호출) |

### 식당 비유

Lv4 `agent.py` 는 파일 이름이 server 같지만 동시에 client 다.

- **밖에서 보면**: HTTP 요청을 받는 "가게(서버)"
- **안에서 보면**: stdio 로 MCP 서버에 주문하는 "손님(클라이언트)"

식당이 손님에게는 가게이고 도매상에게는 손님인 것과 동일하다. 한 프로세스가
방향마다 다른 역할을 가진다.

### 코드에서 어디에 나타나나

`lv4-a2a-server/agent.py`:

```python
# A2A 서버 역할 — FastAPI 로 HTTP 받음
app = FastAPI(title="memo-agent (Lv4 A2A)", lifespan=lifespan)

@app.post("/")
async def jsonrpc(request: Request) -> JSONResponse: ...

# MCP 클라이언트 역할 — 같은 프로세스에서 stdio 로 Lv2 호출
async with stdio_client(MCP_PARAMS) as (read, write):
    async with ClientSession(read, write) as session:
        await session.initialize()
        state.mcp = session
```

한 파일 안에서 두 역할이 공존한다. 이게 헷갈리는 정상 상태다.

---

## 2. 왜 AgentCard 에 MCP 도구를 또 적었나

가장 헷갈리는 부분이고, 답은 **"청중과 프로토콜이 다르기 때문"** 이다.

|              | MCP `tools/list` | AgentCard `skills` |
|--------------|------------------|--------------------|
| **청중**     | LLM (Claude)     | 다른 에이전트       |
| **프로토콜** | MCP / stdio      | A2A / HTTP         |
| **호출 형식**| `tools/call {name, arguments}` | `message/send {parts: [...]}` |
| **응답 단위**| `CallToolResult` (1회) | `Task` (상태 추적) |
| **광고 주체**| Lv2 memo-server  | Lv4 memo-agent     |

**Lv4 의 MCP `add_memo` 와 AgentCard 의 `add_memo` skill 은 우연히 이름만
같을 뿐 다른 계약이다.**

- MCP `add_memo`: stdio 로 `{"content": "..."}` 받아 즉시 결과 dict 반환
- A2A `add_memo` skill: HTTP 로
  `{"parts":[{"kind":"data","data":{"skill":"add_memo","content":"..."}}]}`
  받아 **Task 객체** 를 반환

### Lv5 에서 차이가 분명해진다

Lv5 의 skill 은 MCP 도구와 1:1 매핑이 아니다:

| Lv5 skill (A2A 로 광고) | 내부 구현 |
|-----------------------|----------|
| `add_dated_memo` | MCP `get_today` + A2A `add_memo` **합성** |
| `summary` | A2A `list_memos` + MCP `get_now` **합성** |

즉 AgentCard 는 MCP 도구의 단순 복사가 아니라:

1. **공개 계약(public API)** — 외부 에이전트는 내부에 MCP 서버가 있는지 몰라야
   한다 (캡슐화).
2. **합성 결과** — 여러 도구를 묶어서 만든 능력일 수 있다.
3. **다른 형식** — Task 단위, `examples`, 태그, `inputModes/outputModes` 등
   A2A 메타데이터가 추가된다.

---

## 3. 전체 흐름도

```mermaid
flowchart TB
    EXT["외부 호출자 (사람/에이전트)"]

    subgraph Lv5["Lv5 Orchestrator [A2A 서버 :8002]"]
        L5C["AgentCard.skills = [add_dated_memo, summary]<br/>(합성 능력 광고)"]
        L5A["① MCP 클라이언트 역할<br/>call_tool('get_today')<br/>→ '2026-05-07'"]
        L5B["② A2A 클라이언트 역할<br/>POST message/send<br/>{skill:'add_memo',<br/>content:'[2026-05-07]…'}"]
    end

    subgraph Lv2Clock["clock-server [MCP 서버]"]
        CLK["tools = [get_today, get_now]"]
    end

    subgraph Lv4["Lv4 memo-agent [A2A 서버 :8001]"]
        L4C["AgentCard.skills = [add_memo, list_memos, delete_memo]"]
        L4M["내부적으로 MCP 클라이언트 역할:<br/>call_tool('add_memo', {...})"]
    end

    subgraph Lv2Memo["Lv2 memo-server [MCP 서버]"]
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

## 4. 한 호출이 통과하는 프로토콜 변환

`add_dated_memo` 한 번 호출 시 발생하는 전송/메서드 전환:

```mermaid
sequenceDiagram
    actor User as 사용자
    participant L5 as Lv5
    participant CLK as clock-server
    participant L4 as Lv4
    participant L2 as Lv2

    User->>L5: A2A: message/send {skill:"add_dated_memo", text:"미팅"} (HTTP)
    L5->>CLK: MCP: tools/call get_today (stdio)
    CLK-->>L5: "2026-05-07"
    L5->>L4: A2A: message/send {skill:"add_memo", content:"[2026-05-07] 미팅"} (HTTP)
    L4->>L2: MCP: tools/call add_memo (stdio)
    Note over L2: 파일 쓰기
    L2-->>L4: Task(completed)
    L4-->>L5: A2A 응답
    L5-->>User: A2A 응답
```

같은 JSON-RPC 2.0 골격이지만 **전송(stdio ↔ HTTP)** 과
**메서드 네임스페이스(`tools/*` ↔ `message/*`, `tasks/*`)** 가 매번 바뀐다.
이게 Lv3 README 의 "골격이 같다" 의 진짜 의미다.

---

## 5. 정리 한 줄

- **client/server**: 한 프로세스가 한쪽 문(A2A HTTP) 으로는 손님을 받고,
  반대쪽 문(MCP stdio) 으로는 손님 행세를 한다. 두 문은
  **다른 청중·다른 프로토콜** 이다.
- **AgentCard ≠ MCP tools/list**: AgentCard 는
  "**A2A 세계로 광고하는 공개 계약**", MCP tools 는
  "**내가 내부적으로 빌려 쓰는 도구**". Lv4 에서는 1:1 로 보일 수도 있지만,
  Lv5 에 가면 합성·캡슐화의 자리임이 분명해진다.
