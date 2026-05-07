"""A2A 서버 boilerplate 의 동작 계약 검증.

create_a2a_app 팩토리는 AgentCard 와 skill 핸들러를 받아 FastAPI 앱을
구성한다. 다음을 자동으로 제공해야 한다:
- GET /.well-known/agent-card.json — AgentCard 디스커버리
- POST / — JSON-RPC 디스패처 (message/send, tasks/get)
- skill 추출 (DataPart / TextPart 둘 다)
- Task 생성과 인메모리 저장 (taskId 로 재조회)
- JSON-RPC 표준 에러 매핑 (메서드 없음 -32601, 내부 에러 -32603)
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from shared.infra_a2a import (
    AgentCard,
    AgentSkill,
    SkillRequest,
    SkillResult,
    create_a2a_app,
)


# ---------------------------------------------------------------------------
# 테스트용 가짜 에이전트 — 두 개의 skill (echo, fail) 을 노출
# ---------------------------------------------------------------------------


async def _echo_skill(req: SkillRequest) -> SkillResult:
    """입력을 그대로 응답에 담아 돌려주는 가장 단순한 skill."""
    return SkillResult(data={"echo": req.arguments.get("text", "")})


async def _fail_skill(req: SkillRequest) -> SkillResult:
    """의도적으로 실패해 에러 매핑을 검증하는 skill."""
    raise RuntimeError("의도된 실패")


def _가짜_AgentCard() -> AgentCard:
    """테스트용 두 skill 짜리 AgentCard."""
    return AgentCard(
        name="test-agent",
        description="테스트용 에이전트",
        version="0.1.0",
        url="http://localhost:0/",
        skills=[
            AgentSkill(
                id="echo",
                name="에코",
                description="입력을 그대로 반환",
            ),
            AgentSkill(
                id="fail",
                name="실패",
                description="의도적 실패",
            ),
        ],
    )


@pytest.fixture
def 클라이언트() -> TestClient:
    """매 테스트마다 새 FastAPI 앱과 TestClient 를 만든다."""
    app = create_a2a_app(
        agent_card=_가짜_AgentCard(),
        skill_handlers={"echo": _echo_skill, "fail": _fail_skill},
    )
    return TestClient(app)


# ---------------------------------------------------------------------------
# AgentCard 디스커버리
# ---------------------------------------------------------------------------


class Test_AgentCard_디스커버리:
    """GET /.well-known/agent-card.json 으로 AgentCard 를 가져온다."""

    def test_정상_조회(self, 클라이언트: TestClient) -> None:
        # When
        resp = 클라이언트.get("/.well-known/agent-card.json")

        # Then
        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "test-agent"
        assert body["description"] == "테스트용 에이전트"
        assert len(body["skills"]) == 2
        skill_ids = {s["id"] for s in body["skills"]}
        assert skill_ids == {"echo", "fail"}


# ---------------------------------------------------------------------------
# message/send + Task 흐름
# ---------------------------------------------------------------------------


class Test_message_send_정상_흐름:
    """skill 호출 → Task 생성 → 결과 반환."""

    def test_DataPart로_skill_호출(self, 클라이언트: TestClient) -> None:
        # Given
        req_body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [
                        {
                            "kind": "data",
                            "data": {"skill": "echo", "text": "안녕"},
                        }
                    ],
                    "messageId": "msg-001",
                    "kind": "message",
                }
            },
        }

        # When
        resp = 클라이언트.post("/", json=req_body)

        # Then
        assert resp.status_code == 200
        body = resp.json()
        assert body["jsonrpc"] == "2.0"
        assert body["id"] == 1
        task = body["result"]
        assert task["status"]["state"] == "completed"
        # 응답 메시지의 마지막 part 에 결과 데이터
        agent_msg = task["history"][-1]
        result_part = agent_msg["parts"][0]
        assert result_part["data"]["echo"] == "안녕"


class Test_message_send_실패:
    """skill 핸들러가 예외를 던지면 Task 상태가 failed 로 표시된다."""

    def test_skill_실패는_failed_Task로(self, 클라이언트: TestClient) -> None:
        req_body = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [{"kind": "data", "data": {"skill": "fail"}}],
                    "messageId": "msg-002",
                    "kind": "message",
                }
            },
        }

        resp = 클라이언트.post("/", json=req_body)
        body = resp.json()
        assert body["result"]["status"]["state"] == "failed"

    def test_없는_skill은_failed_Task(self, 클라이언트: TestClient) -> None:
        req_body = {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [{"kind": "data", "data": {"skill": "없는_skill"}}],
                    "messageId": "msg-003",
                    "kind": "message",
                }
            },
        }
        resp = 클라이언트.post("/", json=req_body)
        body = resp.json()
        assert body["result"]["status"]["state"] == "failed"


class Test_tasks_get_재조회:
    """message/send 로 만든 Task 를 tasks/get 으로 다시 가져온다."""

    def test_taskId로_재조회(self, 클라이언트: TestClient) -> None:
        # Given — 먼저 한 번 호출해 Task 를 만든다
        send_resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "parts": [
                            {"kind": "data", "data": {"skill": "echo", "text": "test"}}
                        ],
                        "messageId": "msg-x",
                        "kind": "message",
                    }
                },
            },
        )
        task_id = send_resp.json()["result"]["id"]

        # When — 같은 Task 를 다시 조회
        get_resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tasks/get",
                "params": {"id": task_id},
            },
        )

        # Then
        assert get_resp.status_code == 200
        body = get_resp.json()
        assert body["result"]["id"] == task_id


# ---------------------------------------------------------------------------
# JSON-RPC 표준 에러 매핑
# ---------------------------------------------------------------------------


class Test_JSON_RPC_에러:
    """알 수 없는 method, 잘못된 요청을 JSON-RPC 표준 에러 코드로 반환."""

    def test_알_수_없는_method는_32601(self, 클라이언트: TestClient) -> None:
        resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "unknown/method",
                "params": {},
            },
        )
        body = resp.json()
        assert body["error"]["code"] == -32601

    def test_없는_taskId_조회는_failed_없음을_표시(
        self, 클라이언트: TestClient
    ) -> None:
        resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tasks/get",
                "params": {"id": "없는-task-id"},
            },
        )
        body = resp.json()
        # 에러 또는 not found — 어떤 형태든 명확한 신호
        assert "error" in body or body.get("result") is None


# ---------------------------------------------------------------------------
# TextPart 형태 파싱
# ---------------------------------------------------------------------------


class Test_TextPart_skill_파싱:
    """parts 의 TextPart 가 JSON 문자열이면 그것도 skill 요청으로 인식한다."""

    def test_TextPart_안의_JSON_문자열을_파싱(self, 클라이언트: TestClient) -> None:
        # Given — TextPart 에 JSON 형태 텍스트
        import json as _json

        text_payload = _json.dumps({"skill": "echo", "text": "텍스트경로"})
        req_body = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [{"kind": "text", "text": text_payload}],
                    "messageId": "msg-text",
                    "kind": "message",
                }
            },
        }

        # When
        resp = 클라이언트.post("/", json=req_body)

        # Then
        body = resp.json()
        assert body["result"]["status"]["state"] == "completed"
