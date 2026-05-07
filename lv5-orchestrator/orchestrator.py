"""Lv5 Orchestrator — A2A + MCP 결합.

이 에이전트의 정체성
=====================
- 자기 자신은 A2A **서버** (포트 8002, message/send · tasks/get 노출)
- 동시에 두 개의 도구를 **클라이언트**로서 빌려 쓴다:
    1. MCP 클라이언트 → clock-server (stdio, 같은 폴더)
    2. A2A 클라이언트 → Lv4 memo-agent (HTTP, 포트 8001)
- 두 도구의 결과를 한 흐름으로 묶어 새로운 능력을 만든다.

전체 그림
==========

    [외부 호출자]
         │  A2A (POST /, JSON-RPC)
         ▼
    [Lv5 Orchestrator]
         ├── MCP/stdio → [clock-server]   (오늘 날짜 / 현재 시각)
         └── A2A/HTTP → [Lv4 memo-agent]  (메모 add/list/delete)
                                │
                                └── MCP/stdio → [Lv2 memo-server]

Skill
=====
- add_dated_memo {text}   : 오늘 날짜를 prefix 로 붙여 메모 추가
                            (clock 의 get_today + memo-agent 의 add_memo 결합)
- summary                 : 메모 총 개수와 최신 3건을 현재 시각과 함께 요약
                            (memo-agent 의 list_memos + clock 의 get_now 결합)
"""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# ---------------------------------------------------------------------------
# 1. 외부 의존성 좌표
# ---------------------------------------------------------------------------

HERE = Path(__file__).resolve().parent

# clock-server 는 같은 폴더의 stdio MCP 서버
CLOCK_PARAMS = StdioServerParameters(
    command="uv",
    args=["--directory", str(HERE), "run", "python", "clock_server.py"],
)

# Lv4 memo-agent 는 별도 프로세스 / 별도 포트
MEMO_AGENT_URL = "http://127.0.0.1:8001/"

ORCHESTRATOR_URL = "http://127.0.0.1:8002"

# ---------------------------------------------------------------------------
# 2. Agent Card
# ---------------------------------------------------------------------------

AGENT_CARD: dict[str, Any] = {
    "name": "memo-orchestrator",
    "description": "메모 도우미(memo-agent, A2A) 와 시계(clock-server, MCP) 를 결합해 더 큰 작업을 수행하는 오케스트레이터.",
    "version": "0.1.0",
    "url": ORCHESTRATOR_URL + "/",
    "protocolVersion": "0.3.0",
    "capabilities": {"streaming": False, "pushNotifications": False},
    "defaultInputModes": ["application/json"],
    "defaultOutputModes": ["application/json"],
    "skills": [
        {
            "id": "add_dated_memo",
            "name": "오늘 날짜로 메모 추가",
            "description": "MCP(clock) 으로 오늘 날짜를 받아 prefix 를 붙인 뒤, A2A(memo-agent) 로 메모를 저장한다.",
            "tags": ["memo", "compose", "date"],
            "inputModes": ["application/json"],
            "examples": ['{"skill": "add_dated_memo", "text": "Lv5 학습 끝"}'],
        },
        {
            "id": "summary",
            "name": "메모 요약",
            "description": "A2A(memo-agent) 로 전체 메모를 받고, MCP(clock) 으로 현재 시각을 함께 묶어 총 개수/최신 3건을 돌려준다.",
            "tags": ["memo", "compose", "report"],
            "inputModes": ["application/json"],
            "examples": ['{"skill": "summary"}'],
        },
    ],
}

VALID_SKILLS = {s["id"] for s in AGENT_CARD["skills"]}

# ---------------------------------------------------------------------------
# 3. 작업 저장소
# ---------------------------------------------------------------------------

TASKS: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 4. 전역 상태 — lifespan 으로 채워지는 MCP 세션
# ---------------------------------------------------------------------------


class _State:
    mcp: ClientSession | None = None


state = _State()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """앱 시작 시 clock-server MCP 세션을 띄운다 (memo-agent 는 외부 HTTP 라 별도 연결 불필요)."""
    async with stdio_client(CLOCK_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            state.mcp = session
            yield
            state.mcp = None


# ---------------------------------------------------------------------------
# 5. 외부 도구 호출 — MCP / A2A 둘 다 여기서 처리
# ---------------------------------------------------------------------------


async def call_mcp_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """clock-server MCP 도구 호출 (state.mcp 재사용)."""
    assert state.mcp is not None, "MCP 세션이 준비되지 않았습니다."
    result = await state.mcp.call_tool(name, arguments)
    if result.structuredContent:
        sc = result.structuredContent
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    for block in result.content:
        if hasattr(block, "text"):
            return json.loads(block.text)
    return {}


async def call_memo_agent(skill_args: dict[str, Any]) -> Any:
    """Lv4 memo-agent 에 message/send 를 한 번 보내고 응답 데이터 부분만 추출.

    오케스트레이터가 A2A '클라이언트' 가 되는 유일한 통로다.
    실패 응답(failed task / JSON-RPC error) 은 RuntimeError 로 변환한다.
    """
    body = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "parts": [{"kind": "data", "data": skill_args}],
                "messageId": str(uuid.uuid4()),
                "kind": "message",
            },
        },
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(MEMO_AGENT_URL, json=body)
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(f"memo-agent JSON-RPC error: {payload['error']}")
    task = payload["result"]
    if task["status"]["state"] != "completed":
        last_text = ""
        try:
            last_text = task["history"][-1]["parts"][0].get("text", "")
        except (KeyError, IndexError):
            pass
        raise RuntimeError(f"memo-agent task failed: {last_text or task['status']}")
    last_message = task["history"][-1]
    return last_message["parts"][0]["data"]


# ---------------------------------------------------------------------------
# 6. Skill 핸들러 — A2A 와 MCP 를 결합하는 진짜 비즈니스 로직
# ---------------------------------------------------------------------------


async def skill_add_dated_memo(args: dict[str, Any]) -> dict[str, Any]:
    text = args.get("text", "").strip()
    if not text:
        raise ValueError("text 필드가 비어있습니다.")

    # (1) MCP 로 오늘 날짜 받기
    today_data = await call_mcp_tool("get_today", {})
    today = today_data["today"]

    # (2) A2A 로 메모 추가 (날짜 prefix 적용)
    content = f"[{today}] {text}"
    memo = await call_memo_agent({"skill": "add_memo", "content": content})

    return {
        "memo": memo,
        "via": ["MCP:clock.get_today", "A2A:memo-agent.add_memo"],
    }


async def skill_summary(_args: dict[str, Any]) -> dict[str, Any]:
    # (1) A2A 로 메모 목록
    memos = await call_memo_agent({"skill": "list_memos"})

    # (2) MCP 로 현재 시각
    now_data = await call_mcp_tool("get_now", {})

    return {
        "total": len(memos),
        "latest": memos[:3],
        "summarized_at": now_data["now"],
        "via": ["A2A:memo-agent.list_memos", "MCP:clock.get_now"],
    }


SKILL_HANDLERS = {
    "add_dated_memo": skill_add_dated_memo,
    "summary": skill_summary,
}


# ---------------------------------------------------------------------------
# 7. A2A 메서드 핸들러 (Lv4 와 동일 패턴)
# ---------------------------------------------------------------------------


def _agent_message(*, task_id: str, context_id: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "role": "agent",
        "parts": parts,
        "messageId": str(uuid.uuid4()),
        "taskId": task_id,
        "contextId": context_id,
        "kind": "message",
    }


def _make_task(*, state_name: str, request_message: dict[str, Any], agent_message: dict[str, Any]) -> dict[str, Any]:
    task = {
        "id": agent_message["taskId"],
        "contextId": agent_message["contextId"],
        "status": {"state": state_name, "timestamp": _now_iso()},
        "history": [request_message, agent_message],
        "artifacts": [],
        "kind": "task",
    }
    TASKS[task["id"]] = task
    return task


def _extract_skill_request(message: dict[str, Any]) -> dict[str, Any] | None:
    for part in message.get("parts", []):
        if part.get("kind") == "data" and isinstance(part.get("data"), dict):
            return part["data"]
        if part.get("kind") == "text" and isinstance(part.get("text"), str):
            try:
                parsed = json.loads(part["text"])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    return None


async def handle_message_send(params: dict[str, Any]) -> dict[str, Any]:
    message = params["message"]
    task_id = str(uuid.uuid4())
    context_id = message.get("contextId") or str(uuid.uuid4())

    skill_req = _extract_skill_request(message)
    if not skill_req or "skill" not in skill_req:
        agent_msg = _agent_message(
            task_id=task_id, context_id=context_id,
            parts=[{"kind": "text", "text": "skill 필드가 없습니다. parts 에 {skill, ...args} 를 보내주세요."}],
        )
        return _make_task(state_name="failed", request_message=message, agent_message=agent_msg)

    skill = skill_req["skill"]
    handler = SKILL_HANDLERS.get(skill)
    if handler is None:
        agent_msg = _agent_message(
            task_id=task_id, context_id=context_id,
            parts=[{"kind": "text", "text": f"알 수 없는 skill: {skill}. 사용 가능: {sorted(VALID_SKILLS)}"}],
        )
        return _make_task(state_name="failed", request_message=message, agent_message=agent_msg)

    args = {k: v for k, v in skill_req.items() if k != "skill"}
    try:
        result = await handler(args)
    except Exception as exc:
        agent_msg = _agent_message(
            task_id=task_id, context_id=context_id,
            parts=[{"kind": "text", "text": f"{type(exc).__name__}: {exc}"}],
        )
        return _make_task(state_name="failed", request_message=message, agent_message=agent_msg)

    agent_msg = _agent_message(
        task_id=task_id, context_id=context_id,
        parts=[{"kind": "data", "data": result}],
    )
    return _make_task(state_name="completed", request_message=message, agent_message=agent_msg)


async def handle_tasks_get(params: dict[str, Any]) -> dict[str, Any]:
    task_id = params.get("id")
    if task_id not in TASKS:
        raise LookupError(f"Task not found: {task_id}")
    return TASKS[task_id]


METHOD_HANDLERS = {
    "message/send": handle_message_send,
    "tasks/get": handle_tasks_get,
}


# ---------------------------------------------------------------------------
# 8. FastAPI 앱
# ---------------------------------------------------------------------------

app = FastAPI(title="memo-orchestrator (Lv5)", lifespan=lifespan)


@app.get("/.well-known/agent-card.json")
async def get_agent_card() -> JSONResponse:
    return JSONResponse(AGENT_CARD)


@app.post("/")
async def jsonrpc(request: Request) -> JSONResponse:
    body = await request.json()
    method = body.get("method")
    params = body.get("params", {})
    request_id = body.get("id")

    handler = METHOD_HANDLERS.get(method)
    if handler is None:
        return JSONResponse({
            "jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        })
    try:
        result = await handler(params)
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": result})
    except Exception as exc:
        return JSONResponse({
            "jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"},
        })


def main() -> None:
    """uvicorn 으로 8002 포트에서 서비스 (Lv4 memo-agent 가 8001 에 떠있어야 함)."""
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8002)


if __name__ == "__main__":
    main()
