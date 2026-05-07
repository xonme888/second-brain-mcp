"""test_agent.py — A2A 에이전트 통합 테스트.

FastAPI TestClient 로 실제 HTTP 요청을 보낸다.
TestClient 는 lifespan 을 자동 트리거하므로 내부 MCP 세션도 정상 가동된다.

커버 범위
========
- Agent Card 디스커버리
- JSON-RPC 메서드 미존재 시 -32601
- message/send 정상 흐름 (skill 별)
- 잘못된 skill → failed Task
- tasks/get 으로 작업 재조회

부수효과 정리
============
add_memo 테스트는 ~/.memo-server/memos.json 에 메모를 추가한다.
테스트 마지막에 delete_memo 호출로 정리한다.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent import app


@pytest.fixture(scope="module")
def client() -> Any:
    with TestClient(app) as c:
        yield c


def jsonrpc(rid: int, method: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def user_message_with_skill(skill_args: dict) -> dict:
    return {
        "message": {
            "role": "user",
            "parts": [{"kind": "data", "data": skill_args}],
            "messageId": str(uuid.uuid4()),
            "kind": "message",
        }
    }


def test_Agent_Card_가_well_known_경로에서_노출되고_skill_3개를_광고한다(client) -> None:
    # When
    response = client.get("/.well-known/agent-card.json")

    # Then
    assert response.status_code == 200
    card = response.json()
    assert card["name"] == "memo-agent"
    skill_ids = {s["id"] for s in card["skills"]}
    assert skill_ids == {"add_memo", "list_memos", "delete_memo"}


def test_알_수_없는_JSONRPC_메서드는_표준_에러_32601을_돌려준다(client) -> None:
    # When
    response = client.post("/", json=jsonrpc(1, "unknown/method", {}))

    # Then
    body = response.json()
    assert "error" in body
    assert body["error"]["code"] == -32601


def test_message_send_로_add_memo를_부르면_completed_task가_반환된다(client) -> None:
    # Given
    request = jsonrpc(1, "message/send",
                      user_message_with_skill({"skill": "add_memo", "content": "테스트 메모"}))

    # When
    response = client.post("/", json=request)

    # Then
    body = response.json()
    assert "result" in body
    task = body["result"]
    assert task["status"]["state"] == "completed"

    agent_message = task["history"][-1]
    data_part = agent_message["parts"][0]
    assert data_part["kind"] == "data"
    assert data_part["data"]["content"] == "테스트 메모"

    # Cleanup
    memo_id = data_part["data"]["id"]
    client.post("/", json=jsonrpc(99, "message/send",
                                  user_message_with_skill({"skill": "delete_memo", "memo_id": memo_id})))


def test_없는_skill_은_failed_task로_응답한다(client) -> None:
    # When
    response = client.post("/", json=jsonrpc(1, "message/send",
                                             user_message_with_skill({"skill": "nonexistent"})))

    # Then
    task = response.json()["result"]
    assert task["status"]["state"] == "failed"
    err_msg = task["history"][-1]["parts"][0]["text"]
    assert "알 수 없는 skill" in err_msg


def test_skill_필드가_없으면_failed_task로_응답한다(client) -> None:
    # When: skill 없이 본문만
    response = client.post("/", json=jsonrpc(1, "message/send",
                                             user_message_with_skill({"content": "오타"})))

    # Then
    task = response.json()["result"]
    assert task["status"]["state"] == "failed"


def test_tasks_get_으로_방금_만든_task를_id로_재조회할_수_있다(client) -> None:
    # Given: list_memos 로 작업 하나 만든다 (부수효과 없음)
    create = client.post("/", json=jsonrpc(1, "message/send",
                                           user_message_with_skill({"skill": "list_memos"})))
    task_id = create.json()["result"]["id"]

    # When
    fetched = client.post("/", json=jsonrpc(2, "tasks/get", {"id": task_id}))

    # Then
    task = fetched.json()["result"]
    assert task["id"] == task_id
    assert task["status"]["state"] == "completed"
