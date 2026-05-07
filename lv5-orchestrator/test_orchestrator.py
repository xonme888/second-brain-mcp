"""test_orchestrator.py — 오케스트레이터 단위/통합 테스트.

전략
====
- 외부 의존성을 전부 진짜로 띄우면 테스트가 무거워지므로
  `call_memo_agent` (A2A 로 Lv4 부르는 함수) 만 monkeypatch 로 가짜 응답을 시킨다.
- `call_mcp_tool` (clock-server 부르는 함수) 은 진짜로 둔다.
  같은 폴더의 clock_server.py 를 lifespan 이 spawn 하므로 외부 서비스가 없어도 동작.

이 전략의 효과
==============
- A2A 클라이언트 호출 형식은 fake 가 받아본 인자(captured calls)로 검증.
- MCP 호출은 실제로 일어나므로 lifespan/세션 결합도 같이 검증된다.
- 테스트 시간: 모듈당 lifespan 1회 → clock-server 1회 spawn.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

import orchestrator
from orchestrator import app


@pytest.fixture
def fake_memo_agent(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """call_memo_agent 를 가짜로 대체. 받은 호출 인자를 리스트로 캡처해서 돌려준다."""
    captured: list[dict[str, Any]] = []

    async def fake(skill_args: dict[str, Any]) -> Any:
        captured.append(skill_args)
        if skill_args["skill"] == "add_memo":
            return {"id": 999, "content": skill_args["content"], "created_at": "fake-ts"}
        if skill_args["skill"] == "list_memos":
            return [
                {"id": 3, "content": "셋", "created_at": "ts3"},
                {"id": 2, "content": "둘", "created_at": "ts2"},
                {"id": 1, "content": "하나", "created_at": "ts1"},
            ]
        return {}

    monkeypatch.setattr(orchestrator, "call_memo_agent", fake)
    return captured


@pytest.fixture(scope="module")
def client() -> Any:
    """TestClient 가 lifespan 을 자동 트리거 → clock-server MCP 가 진짜로 뜬다."""
    with TestClient(app) as c:
        yield c


def jsonrpc(rid: int, method: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def msg(skill_args: dict) -> dict:
    return {
        "message": {
            "role": "user",
            "parts": [{"kind": "data", "data": skill_args}],
            "messageId": str(uuid.uuid4()),
            "kind": "message",
        }
    }


def test_Agent_Card_가_skill_2개를_광고한다(client) -> None:
    # When
    response = client.get("/.well-known/agent-card.json")

    # Then
    assert response.status_code == 200
    card = response.json()
    assert card["name"] == "memo-orchestrator"
    skill_ids = {s["id"] for s in card["skills"]}
    assert skill_ids == {"add_dated_memo", "summary"}


def test_add_dated_memo는_오늘_날짜_prefix를_붙여_memo_agent에_전달한다(
    client, fake_memo_agent: list[dict[str, Any]]
) -> None:
    # Given
    request = jsonrpc(1, "message/send",
                      msg({"skill": "add_dated_memo", "text": "테스트 본문"}))

    # When
    response = client.post("/", json=request)

    # Then: completed task
    body = response.json()
    task = body["result"]
    assert task["status"]["state"] == "completed"

    # 가짜 memo-agent 가 받은 인자 확인 — content 가 "[YYYY-MM-DD] 테스트 본문" 형태
    assert len(fake_memo_agent) == 1
    call = fake_memo_agent[0]
    assert call["skill"] == "add_memo"
    assert call["content"].endswith("] 테스트 본문")
    # 날짜 prefix 가 [YYYY-MM-DD] 모양
    assert call["content"][0] == "[" and call["content"][11] == "]"

    # 응답 data 에 memo 와 via (어떤 도구를 거쳤는지) 가 들어있다
    data = task["history"][-1]["parts"][0]["data"]
    assert data["memo"]["id"] == 999
    assert "MCP:clock.get_today" in data["via"]
    assert "A2A:memo-agent.add_memo" in data["via"]


def test_summary는_total과_latest_3건과_via를_돌려준다(
    client, fake_memo_agent: list[dict[str, Any]]
) -> None:
    # When
    response = client.post("/", json=jsonrpc(1, "message/send", msg({"skill": "summary"})))

    # Then
    task = response.json()["result"]
    assert task["status"]["state"] == "completed"
    data = task["history"][-1]["parts"][0]["data"]

    assert data["total"] == 3
    assert len(data["latest"]) == 3
    assert data["latest"][0]["content"] == "셋"  # 최신순 가정
    assert "summarized_at" in data
    assert "A2A:memo-agent.list_memos" in data["via"]
    assert "MCP:clock.get_now" in data["via"]

    # 가짜 memo-agent 는 list_memos 한 번 호출됨
    assert any(c["skill"] == "list_memos" for c in fake_memo_agent)


def test_text_가_빈_add_dated_memo는_failed_task로_응답한다(
    client, fake_memo_agent: list[dict[str, Any]]
) -> None:
    # When
    response = client.post("/", json=jsonrpc(1, "message/send",
                                             msg({"skill": "add_dated_memo", "text": ""})))

    # Then
    task = response.json()["result"]
    assert task["status"]["state"] == "failed"

    # memo-agent 까지 가지 않고 실패해야 한다 (clock 호출도 없으므로 captured 비어있음)
    assert len(fake_memo_agent) == 0


def test_없는_skill은_failed_task로_응답한다(client) -> None:
    # When
    response = client.post("/", json=jsonrpc(1, "message/send", msg({"skill": "nonexistent"})))

    # Then
    task = response.json()["result"]
    assert task["status"]["state"] == "failed"


def test_알_수_없는_method는_JSONRPC_32601(client) -> None:
    # When
    response = client.post("/", json=jsonrpc(1, "unknown/method", {}))

    # Then
    body = response.json()
    assert body["error"]["code"] == -32601
