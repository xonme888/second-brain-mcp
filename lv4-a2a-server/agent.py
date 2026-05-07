"""Lv4 A2A 메모 도우미 에이전트.

이 파일은 HTTP + JSON-RPC 2.0 으로 동작하는 A2A 에이전트 한 개입니다.
다른 에이전트(=A2A 클라이언트)가 메모 추가/조회/삭제 작업을 이 에이전트에게
위임할 수 있습니다.

전체 구조 (위에서 아래로 흐름)
==================================

  [A2A 클라이언트] ──HTTP+JSON-RPC─▶ [이 에이전트] ──MCP/stdio─▶ [Lv2 memo-server]
                                                                       │
                                                                       ▼
                                                            ~/.memo-server/memos.json

엔드포인트
==========
- GET  /.well-known/agent-card.json  — Agent Card (디스커버리)
- POST /                              — JSON-RPC 메서드 처리
                                         · message/send : skill 호출
                                         · tasks/get    : 작업 상태 조회

skill 디스패치
==============
클라이언트가 보내는 메시지의 첫 DataPart 에서 {"skill": "...", ...인자} 를 읽어
세 skill (add_memo / list_memos / delete_memo) 중 하나로 라우팅한다.

학습 포인트
==========
- A2A 도 결국 JSON-RPC + 디스커버리. Lv3 의 MCP 와 골격이 동일하다.
- 에이전트는 자기 능력을 Agent Card 로 광고하고, 작업(Task) 단위로 요청을 받는다.
- 이 에이전트의 "구현"은 사실상 Lv2 MCP 도구를 부르는 얇은 래퍼다.
"""

from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# ---------------------------------------------------------------------------
# 1. 내부 도구 — Lv2 MCP 서버 위치
# ---------------------------------------------------------------------------

MCP_SERVER_DIR = Path(__file__).resolve().parent.parent / "lv2-mcp-server"
MCP_PARAMS = StdioServerParameters(
    command="uv",
    args=["--directory", str(MCP_SERVER_DIR), "run", "python", "server.py"],
)

# ---------------------------------------------------------------------------
# 2. Agent Card — A2A 클라이언트가 디스커버리하는 메타데이터
# ---------------------------------------------------------------------------

AGENT_URL = "http://localhost:8001"

AGENT_CARD: dict[str, Any] = {
    "name": "memo-agent",
    "description": "메모를 추가/조회/삭제하는 한국어 에이전트. 내부적으로 MCP memo-server 를 도구로 사용한다.",
    "version": "0.1.0",
    "url": AGENT_URL + "/",
    "protocolVersion": "0.3.0",
    "capabilities": {"streaming": False, "pushNotifications": False},
    "defaultInputModes": ["application/json"],
    "defaultOutputModes": ["application/json"],
    "skills": [
        {
            "id": "add_memo",
            "name": "메모 추가",
            "description": "메모 본문(content)을 받아 저장한다.",
            "tags": ["memo", "create"],
            "inputModes": ["application/json"],
            "examples": ['{"skill": "add_memo", "content": "회의 자료 준비"}'],
        },
        {
            "id": "list_memos",
            "name": "메모 목록",
            "description": "저장된 모든 메모를 최신순으로 반환한다.",
            "tags": ["memo", "read"],
            "inputModes": ["application/json"],
            "examples": ['{"skill": "list_memos"}'],
        },
        {
            "id": "delete_memo",
            "name": "메모 삭제",
            "description": "memo_id 에 해당하는 메모를 삭제한다.",
            "tags": ["memo", "delete"],
            "inputModes": ["application/json"],
            "examples": ['{"skill": "delete_memo", "memo_id": 3}'],
        },
    ],
}

VALID_SKILLS = {s["id"] for s in AGENT_CARD["skills"]}

# ---------------------------------------------------------------------------
# 3. 작업 저장소 — taskId 로 작업을 다시 조회하기 위한 인메모리 dict
#    (실제 운영 환경에서는 Redis, DB 등으로 대체)
# ---------------------------------------------------------------------------

TASKS: dict[str, dict[str, Any]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 4. MCP 세션 — 앱 수명동안 한 번만 띄우고 재사용
# ---------------------------------------------------------------------------


class _State:
    """앱 전역 상태. lifespan 에서 채워진다."""

    mcp: ClientSession | None = None


state = _State()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """서버 기동 시 MCP 도구 서버에 접속, 종료 시 정리."""
    async with stdio_client(MCP_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            state.mcp = session
            yield
            state.mcp = None


async def call_mcp_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """이 에이전트가 자기 도구를 부르는 유일한 통로."""
    assert state.mcp is not None, "MCP 세션이 아직 준비되지 않았습니다."
    result = await state.mcp.call_tool(name, args)
    if result.structuredContent:
        # structuredContent 가 {"result": [...]} 형태면 풀어서 돌려준다
        sc = result.structuredContent
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    for block in result.content:
        if hasattr(block, "text"):
            return json.loads(block.text)
    return {}


# ---------------------------------------------------------------------------
# 5. A2A 메서드 핸들러
# ---------------------------------------------------------------------------


def _make_task(
    *,
    state_name: str,
    request_message: dict[str, Any],
    agent_message: dict[str, Any],
) -> dict[str, Any]:
    task_id = agent_message["taskId"]
    context_id = agent_message["contextId"]
    task = {
        "id": task_id,
        "contextId": context_id,
        "status": {"state": state_name, "timestamp": _now()},
        "history": [request_message, agent_message],
        "artifacts": [],
        "kind": "task",
    }
    TASKS[task_id] = task
    return task


def _agent_message(
    *,
    task_id: str,
    context_id: str,
    parts: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "role": "agent",
        "parts": parts,
        "messageId": str(uuid.uuid4()),
        "taskId": task_id,
        "contextId": context_id,
        "kind": "message",
    }


def _extract_skill_request(message: dict[str, Any]) -> dict[str, Any] | None:
    """message.parts 에서 첫 번째 skill 요청 dict 를 꺼낸다.

    - DataPart (kind=data): part["data"] 자체를 사용
    - TextPart (kind=text): part["text"] 가 JSON 이면 파싱해서 사용
    """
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
    """message/send: 메시지에서 skill 을 추출, MCP 도구를 호출, Task 로 응답."""
    message = params["message"]
    task_id = str(uuid.uuid4())
    context_id = message.get("contextId") or str(uuid.uuid4())

    skill_request = _extract_skill_request(message)
    if not skill_request or "skill" not in skill_request:
        agent_msg = _agent_message(
            task_id=task_id,
            context_id=context_id,
            parts=[{"kind": "text", "text": "skill 필드가 없습니다. parts 에 {skill, ...args} 를 넣어 보내주세요."}],
        )
        return _make_task(state_name="failed", request_message=message, agent_message=agent_msg)

    skill = skill_request["skill"]
    if skill not in VALID_SKILLS:
        agent_msg = _agent_message(
            task_id=task_id,
            context_id=context_id,
            parts=[{"kind": "text", "text": f"알 수 없는 skill: {skill}. 사용 가능: {sorted(VALID_SKILLS)}"}],
        )
        return _make_task(state_name="failed", request_message=message, agent_message=agent_msg)

    args = {k: v for k, v in skill_request.items() if k != "skill"}

    try:
        tool_result = await call_mcp_tool(skill, args)
    except Exception as exc:
        agent_msg = _agent_message(
            task_id=task_id,
            context_id=context_id,
            parts=[{"kind": "text", "text": f"내부 도구 호출 실패: {exc}"}],
        )
        return _make_task(state_name="failed", request_message=message, agent_message=agent_msg)

    agent_msg = _agent_message(
        task_id=task_id,
        context_id=context_id,
        parts=[{"kind": "data", "data": tool_result}],
    )
    return _make_task(state_name="completed", request_message=message, agent_message=agent_msg)


async def handle_tasks_get(params: dict[str, Any]) -> dict[str, Any]:
    """tasks/get: 저장된 작업을 id 로 조회."""
    task_id = params.get("id")
    if task_id not in TASKS:
        raise LookupError(f"Task not found: {task_id}")
    return TASKS[task_id]


METHOD_HANDLERS = {
    "message/send": handle_message_send,
    "tasks/get": handle_tasks_get,
}


# ---------------------------------------------------------------------------
# 6. FastAPI 앱 — JSON-RPC 디스패처와 Agent Card 엔드포인트
# ---------------------------------------------------------------------------

app = FastAPI(title="memo-agent (Lv4 A2A)", lifespan=lifespan)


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
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        })
    try:
        result = await handler(params)
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": result})
    except Exception as exc:
        return JSONResponse({
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"},
        })


def main() -> None:
    """uvicorn 으로 8001 포트에서 서비스."""
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)


if __name__ == "__main__":
    main()
