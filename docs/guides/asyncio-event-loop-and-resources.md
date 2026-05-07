# asyncio 이벤트 루프와 자원 lifecycle — 흔한 함정

> 본 프로젝트의 `main_mcp_facade.py` 를 만들면서 마주친 실제 버그를 재료로,
> Python `asyncio` 의 이벤트 루프와 외부 자원(httpx 클라이언트, DB 커넥션 등)
> 이 어떻게 묶이는지 정리한다.

---

## 1. 한 줄 요약

> **asyncio 의 모든 비동기 자원은 "어느 이벤트 루프에서 처음 사용됐는가"에
> 묶인다.** 다른 루프에서 같은 자원을 다시 쓰려고 하면 깨진다.

---

## 2. 이벤트 루프란

`asyncio` 는 단일 쓰레드에서 여러 코루틴을 번갈아 실행하기 위한 **스케줄러** 다.
이 스케줄러가 "이벤트 루프(Event Loop)" 다.

```
┌─────────────────── 이벤트 루프 ───────────────────┐
│                                                    │
│  코루틴 A 실행 → await ... → 잠시 양보             │
│  코루틴 B 실행 → await ... → 잠시 양보             │
│  코루틴 A 다시 실행 (await 가 끝남) → 종료         │
│  코루틴 B 다시 실행 → 종료                         │
│                                                    │
│  관리하는 자원:                                    │
│   - 열려있는 소켓                                  │
│   - 등록된 타이머                                  │
│   - 진행 중인 future / task                        │
│   - 콜백 큐                                        │
└────────────────────────────────────────────────────┘
```

이 자원들은 **루프 인스턴스에 매달려 있다**. 루프가 종료되면 같이 닫힌다.

---

## 3. `asyncio.run()` 은 매번 새 루프를 만든다

```python
import asyncio

async def 작업():
    return "결과"

asyncio.run(작업())  # 루프 #1 생성 → 작업 실행 → 루프 #1 종료
asyncio.run(작업())  # 루프 #2 생성 → 작업 실행 → 루프 #2 종료
```

각 `asyncio.run()` 호출은 **새 이벤트 루프를 만들고, 코루틴을 끝까지 실행하고,
루프를 닫는다**. 두 호출 사이에 어떤 자원도 공유되지 않는다 — 깔끔한 격리.

이게 단순한 스크립트에는 좋다. 그러나 **상태를 가진 외부 자원**이 두 호출
사이를 넘나들어야 하면 함정이 된다.

---

## 4. 우리 프로젝트의 실제 버그

`main_mcp_facade.py` 의 초기 구현 (수정 전):

```python
def _build_mcp_server() -> FastMCP:
    settings = FacadeSettings()

    # ① 동기 컨텍스트에서 httpx 클라이언트 생성 (아직 어떤 루프에도 안 묶임)
    http_client = httpx.AsyncClient(timeout=30.0)

    capture_bridge = build_capture_bridge(settings=settings, http_client=http_client)
    recall_bridge  = build_recall_bridge( settings=settings, http_client=http_client)

    # ② 루프 #1 생성 → discover() 실행 → 루프 #1 종료
    asyncio.run(capture_bridge.discover())

    # ③ 루프 #2 생성 → discover() 실행 → 루프 #2 종료
    asyncio.run(recall_bridge.discover())

    mcp = FastMCP("second-brain")
    # ... tool 등록 ...
    return mcp


def main():
    mcp = _build_mcp_server()
    # ④ 루프 #3 생성 → MCP stdio 처리 (tool 호출들 여기서 실행됨)
    mcp.run()
```

### 실제 일어나는 일

| 단계 | 무슨 일 | httpx connection pool 상태 |
|----|----|----|
| ① | 동기 코드. `AsyncClient()` 생성자만 호출 — 아직 HTTP 연결 0 | 비어있음 |
| ② | 루프 #1 안에서 첫 번째 HTTP 요청 발생. `localhost:8003` 에 TCP 소켓 열림. 응답 수신 후 소켓을 **pool 에 보관** (재사용 위해). **루프 #1 종료** | TCP 소켓 1개. 그 소켓의 read/write 콜백은 **이미 닫힌 루프 #1 에 등록됨** |
| ③ | 루프 #2 안에서 두 번째 HTTP 요청 발생. httpx 가 pool 에서 기존 소켓 가져오려 함. 그러나 그 소켓은 닫힌 루프 #1 의 자원 → `RuntimeError: ... event loop is closed` | (깨짐) |
| ④ | mcp.run() 이 루프 #3 시작. 사용자가 tool 호출하면 또 같은 client 를 다른 루프에서 쓰려고 함 → 같은 에러 | (깨짐) |

### 핵심 문장

> **`httpx.AsyncClient` 를 동기 컨텍스트에서 생성하는 건 OK. 그러나 첫 번째
> async 호출이 일어난 순간, 그 client 의 connection pool 이 그 시점의 이벤트
> 루프에 묶인다. 그 루프가 닫히면 client 도 사실상 깨진다.**

---

## 5. 왜 격리가 깨지면 안 좋은가 — 공식 문서가 말하는 이유

Python 공식 문서의 `asyncio` 가이드:

> Asynchronous I/O sockets, transports, and other resources are tied to a
> specific event loop. Reusing them across loops is undefined behavior.

undefined behavior 라는 건 운이 좋으면 동작하고 운이 나쁘면 hang 또는 RuntimeError
가 난다는 뜻. **운에 의존하는 코드는 production 에 두면 안 된다**.

---

## 6. 올바른 패턴 — 한 루프 안에서 모든 async 작업

```python
from contextlib import asynccontextmanager
from typing import AsyncIterator

import httpx
from mcp.server.fastmcp import FastMCP


# 모듈 전역 상태 — lifespan 으로 채워진다
class _State:
    capture: A2AToMcpBridge | None = None
    http: httpx.AsyncClient | None = None


_state = _State()


@asynccontextmanager
async def _lifespan(server: FastMCP) -> AsyncIterator[None]:
    """MCP 서버 시작/종료 시점에 호출 — mcp.run() 이 만든 같은 루프 안에서 실행."""
    # 시작
    _state.http = httpx.AsyncClient(timeout=30.0)
    _state.capture = build_capture_bridge(http_client=_state.http)
    await _state.capture.discover()      # ← 같은 루프

    yield                                # ← 서버가 tool 호출들을 처리하는 시간

    # 종료
    await _state.http.aclose()           # ← 같은 루프


mcp = FastMCP("second-brain", lifespan=_lifespan)


@mcp.tool()
async def capture_text(text: str) -> dict:
    """tool 호출도 같은 루프에서 실행 — _state.capture 안전하게 사용 가능."""
    return await _state.capture.invoke_tool(
        tool_name="capture",
        arguments={"source_kind": "markdown", "raw_payload": {"text": text}},
    )


def main() -> None:
    mcp.run()        # 단 한 번 루프 생성. lifespan + 모든 tool 호출이 그 안에서.
```

### 무엇이 달라졌나

- `asyncio.run()` 호출 0회 — `mcp.run()` 이 자기 안에서 한 번만 루프 만듦
- `httpx.AsyncClient` 의 첫 호출(`discover()`) 도 mcp 의 루프 안에서 — 이후 모든
  tool 호출도 같은 루프 → connection pool 재사용 안전
- 루프 종료 시점(yield 다음) 에 `aclose()` 명시 — 누수 없음

---

## 7. FastAPI 와 같은 패턴

이 lifespan 패턴은 FastAPI 의 lifespan 과 정확히 같은 모양이다:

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

실제로 본 프로젝트의 `apps/second_brain/src/second_brain/main_capture.py` 도
이 패턴을 사용하고 있다. **외부 자원이 있는 모든 비동기 진입점은 이 패턴이 정답**.

---

## 8. 왜 `asyncio.get_event_loop()` 도 쓰면 안 되는가 (추가)

오래된 코드에서 자주 보이는 패턴:

```python
loop = asyncio.get_event_loop()  # 실행 중 루프가 없으면 새로 만들어 줌 (Python 3.10 까지)
loop.run_until_complete(작업())
```

Python 3.10 부터 `get_event_loop()` 는 deprecated 다. 3.12 에서는 실행 중 루프가
없으면 그냥 `DeprecationWarning` 을 내고, 3.14 부터는 에러를 낼 예정.

**현대 Python (3.11+) 에서는**:
- 진입점에서 한 번 `asyncio.run(main())` 또는 프레임워크가 관리하는 루프
- 그 외 모든 곳은 이미 루프 안에 있다는 가정으로 `await` 사용
- "루프를 가져와야 하는" 상황이 생기면 보통 설계가 잘못된 신호

---

## 9. 한 페이지 체크리스트

비동기 진입점을 만들 때:

- [ ] `asyncio.run()` 은 진입점에서 **딱 한 번** 만 호출
- [ ] 외부 자원 (httpx 클라이언트, DB driver, Neo4j AsyncDriver 등) 은 lifespan
      안에서 만들고 정리
- [ ] 각 자원의 첫 사용은 lifespan 의 yield **이전** (즉 startup 단계) 에 일어남
- [ ] yield **이후** (shutdown) 에 명시적 close/aclose
- [ ] tool / 라우터 핸들러 안에서 `asyncio.run()` 또는 `asyncio.get_event_loop()`
      절대 호출 금지 — 이미 루프 안이다
- [ ] 동기 컨텍스트에서 `AsyncClient()` 생성자 호출은 OK (lazy 라 안 깨짐).
      하지만 그 직후 `asyncio.run(...)` 으로 호출하면 그 시점부터 루프에 묶여
      그 루프 외에서는 못 씀

---

## 10. 본 프로젝트에서의 적용

- `main_capture.py` / `main_recall.py` — FastAPI lifespan 으로 신규 자원
  (Neo4j driver 등) 을 안전하게 시작/정리
- `main_mcp_facade.py` — FastMCP lifespan 으로 동일 패턴 (이 가이드의 사례)
- `composition.py` — `asynccontextmanager` 로 어댑터 조립과 정리를 묶어,
  진입점이 같은 패턴으로 사용

세 곳 모두 같은 형태(lifespan / async context manager) 를 쓰는 게 의도적이다.
한 패턴을 익히면 모든 진입점에 적용 가능.
