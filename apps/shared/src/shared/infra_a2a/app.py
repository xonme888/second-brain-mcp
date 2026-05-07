"""create_a2a_app — A2A 서버 FastAPI 앱 팩토리.

도메인 패키지에서:
    app = create_a2a_app(
        agent_card=MY_AGENT_CARD,
        skill_handlers={"add_memo": handle_add_memo, "list_memos": handle_list_memos},
    )

한 줄로 다음을 자동 제공한다:
- GET /.well-known/agent-card.json — AgentCard JSON 응답
- POST / — JSON-RPC 디스패처 (message/send, tasks/get)
- skill 추출, Task 생성, JSON-RPC 에러 매핑

Task 저장은 인메모리 dict — 본 단계의 의식적 단순화. 영구 저장이 필요하면
저장소를 인자로 받도록 확장 가능.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from shared.infra_a2a.models import (
    AgentCard,
    SkillHandler,
    SkillRequest,
    SkillResult,
)


def _이제_iso() -> str:
    """타임스탬프를 ISO-8601 UTC 문자열로 돌려준다 (초 단위 정밀도)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _skill_요청_추출(message: dict[str, Any]) -> dict[str, Any] | None:
    """A2A message 의 parts 에서 첫 번째 skill 요청 dict 를 꺼낸다.

    DataPart (kind=data) 면 part["data"] 를 그대로 사용. TextPart (kind=text)
    면 part["text"] 가 JSON 문자열일 때만 파싱해서 사용. 둘 다 아니면 None.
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


def _agent_message(
    *, task_id: str, context_id: str, parts: list[dict[str, Any]]
) -> dict[str, Any]:
    """에이전트가 만드는 응답 메시지의 표준 구조."""
    return {
        "role": "agent",
        "parts": parts,
        "messageId": str(uuid.uuid4()),
        "taskId": task_id,
        "contextId": context_id,
        "kind": "message",
    }


def _make_task(
    *,
    state: str,
    request_message: dict[str, Any],
    agent_message: dict[str, Any],
) -> dict[str, Any]:
    """A2A Task 의 표준 구조를 만든다.

    state 는 "completed" / "failed" 등. history 에는 요청 메시지와 응답 메시지가
    순서대로 들어가 감사 추적이 가능하다.
    """
    task_id = agent_message["taskId"]
    context_id = agent_message["contextId"]
    return {
        "id": task_id,
        "contextId": context_id,
        "status": {"state": state, "timestamp": _이제_iso()},
        "history": [request_message, agent_message],
        "artifacts": [],
        "kind": "task",
    }


def create_a2a_app(
    *,
    agent_card: AgentCard,
    skill_handlers: dict[str, SkillHandler],
) -> FastAPI:
    """AgentCard 와 skill 핸들러를 받아 A2A FastAPI 앱을 만든다.

    이 팩토리 한 함수가 lv4/lv5 의 손코딩 boilerplate 전체를 대체한다 —
    호출 측은 자기 도메인의 AgentCard 와 skill_handlers 만 챙기면 된다.

    Task 저장소는 인메모리 dict — 학습/포트폴리오 단계의 의식적 단순화.
    """
    app = FastAPI(title=agent_card.name)
    tasks_store: dict[str, dict[str, Any]] = {}

    @app.get("/.well-known/agent-card.json")
    async def get_agent_card() -> JSONResponse:
        """AgentCard 디스커버리 — A2A 클라이언트가 가장 먼저 호출한다."""
        return JSONResponse(agent_card.model_dump(by_alias=False))

    @app.post("/")
    async def jsonrpc(request: Request) -> JSONResponse:
        """JSON-RPC 디스패처 — message/send 와 tasks/get 두 메서드 처리."""
        body = await request.json()
        method = body.get("method")
        params = body.get("params", {})
        request_id = body.get("id")

        if method == "message/send":
            try:
                result = await _handle_message_send(
                    params=params,
                    skill_handlers=skill_handlers,
                    valid_skills={s.id for s in agent_card.skills},
                    tasks_store=tasks_store,
                )
                return JSONResponse(
                    {"jsonrpc": "2.0", "id": request_id, "result": result}
                )
            except Exception as exc:
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {
                            "code": -32603,
                            "message": f"{type(exc).__name__}: {exc}",
                        },
                    }
                )

        if method == "tasks/get":
            task_id = params.get("id")
            task = tasks_store.get(task_id) if task_id else None
            if task is None:
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {
                            "code": -32602,
                            "message": f"Task not found: {task_id}",
                        },
                    }
                )
            return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": task})

        # 알 수 없는 method 는 표준 -32601 에러
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        )

    return app


async def _handle_message_send(
    *,
    params: dict[str, Any],
    skill_handlers: dict[str, SkillHandler],
    valid_skills: set[str],
    tasks_store: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """message/send 한 호출을 처리하고 Task dict 를 돌려준다.

    skill 추출 → 유효성 검사 → 핸들러 호출 → Task 생성 → 저장.
    핸들러 예외와 잘못된 skill 모두 failed Task 로 변환된다.
    """
    message = params["message"]
    task_id = str(uuid.uuid4())
    context_id = message.get("contextId") or str(uuid.uuid4())

    skill_request = _skill_요청_추출(message)
    if skill_request is None or "skill" not in skill_request:
        return _failed_task(
            request_message=message,
            task_id=task_id,
            context_id=context_id,
            tasks_store=tasks_store,
            reason=(
                "skill 필드가 없습니다. parts 에 {skill, ...args} 를 넣어 보내주세요."
            ),
        )

    skill = skill_request["skill"]
    if skill not in valid_skills or skill not in skill_handlers:
        return _failed_task(
            request_message=message,
            task_id=task_id,
            context_id=context_id,
            tasks_store=tasks_store,
            reason=f"알 수 없는 skill: {skill}. 사용 가능: {sorted(valid_skills)}",
        )

    arguments = {k: v for k, v in skill_request.items() if k != "skill"}
    handler = skill_handlers[skill]

    try:
        result: SkillResult = await handler(
            SkillRequest(
                skill_id=skill,
                arguments=arguments,
                task_id=task_id,
                context_id=context_id,
            )
        )
    except Exception as exc:
        return _failed_task(
            request_message=message,
            task_id=task_id,
            context_id=context_id,
            tasks_store=tasks_store,
            reason=f"핸들러 실패: {type(exc).__name__}: {exc}",
        )

    parts: list[dict[str, Any]] = [{"kind": "data", "data": result.data}]
    if result.text:
        parts.append({"kind": "text", "text": result.text})

    agent_msg = _agent_message(task_id=task_id, context_id=context_id, parts=parts)
    task = _make_task(
        state="completed", request_message=message, agent_message=agent_msg
    )
    tasks_store[task_id] = task
    return task


def _failed_task(
    *,
    request_message: dict[str, Any],
    task_id: str,
    context_id: str,
    tasks_store: dict[str, dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    """failed Task 한 건을 만들고 저장소에 기록한 뒤 돌려준다."""
    agent_msg = _agent_message(
        task_id=task_id,
        context_id=context_id,
        parts=[{"kind": "text", "text": reason}],
    )
    task = _make_task(
        state="failed", request_message=request_message, agent_message=agent_msg
    )
    tasks_store[task_id] = task
    return task
