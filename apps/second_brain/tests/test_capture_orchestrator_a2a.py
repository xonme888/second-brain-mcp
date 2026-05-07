"""Capture Orchestrator A2A 서버 통합 테스트.

도메인 서비스 + A2A boilerplate + FastAPI 한 사이클을 TestClient 로 검증한다.
HTTP+JSON-RPC 호출이 도메인 capture 와 한 사이클 끝에서 끝까지 동작하는지가
SB-M3 게이트의 핵심.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from second_brain.domain.capture_service import CaptureOrchestratorService
from second_brain.domain.entities import SourceKind
from second_brain.infrastructure.card_memory import InMemoryCardRepository
from second_brain.infrastructure.graph_memory import InMemoryKnowledgeGraph
from second_brain.infrastructure.source_markdown import MarkdownNoteAdapter
from second_brain.infrastructure.srs_sm2 import InMemorySrsScheduler
from second_brain.presentation.capture_orchestrator import (
    create_capture_orchestrator_app,
)
from shared.infra_embedding import (
    EmbeddingRouter,
    FakeExternalEmbedder,
    FakeLocalEmbedder,
)
from shared.infra_llm import (
    FakeExternalLLMClient,
    FakeLocalLLMClient,
    LLMRouter,
)
from shared.infra_obsidian import NoopObsidianAdapter
from shared.infra_vector import InMemoryVectorStore


@pytest.fixture
def 클라이언트() -> TestClient:
    """완전한 어댑터 조립으로 A2A 앱을 만들어 TestClient 로 감싼다."""
    service = CaptureOrchestratorService(
        source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
        embedding=EmbeddingRouter(
            external=FakeExternalEmbedder(model_name="fake-ext", dim=8),
            local=FakeLocalEmbedder(model_name="fake-local", dim=8),
        ),
        vector_store=InMemoryVectorStore(),
        llm=LLMRouter(
            external=FakeExternalLLMClient(model_name="fake-ext-llm"),
            local=FakeLocalLLMClient(model_name="fake-local-llm"),
        ),
        graph=InMemoryKnowledgeGraph(),
        cards=InMemoryCardRepository(),
        srs=InMemorySrsScheduler(),
        obsidian=NoopObsidianAdapter(),
    )
    app = create_capture_orchestrator_app(service=service)
    return TestClient(app)


class Test_AgentCard:
    """A2A 디스커버리로 capture skill 한 개가 보인다."""

    def test_capture_skill_노출(self, 클라이언트: TestClient) -> None:
        resp = 클라이언트.get("/.well-known/agent-card.json")
        body = resp.json()
        assert body["name"] == "capture-orchestrator"
        skill_ids = {s["id"] for s in body["skills"]}
        assert "capture" in skill_ids


class Test_capture_skill_호출:
    """JSON-RPC message/send 한 호출이 7단계를 끝까지 통과한다."""

    def test_정상_캡처_completed_Task(self, 클라이언트: TestClient) -> None:
        # When
        resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "parts": [
                            {
                                "kind": "data",
                                "data": {
                                    "skill": "capture",
                                    "source_kind": "markdown",
                                    "raw_payload": {
                                        "text": "확증편향에 대한 메모 — 인지편향의 한 종류"
                                    },
                                },
                            }
                        ],
                        "messageId": "msg-1",
                        "kind": "message",
                    }
                },
            },
        )

        # Then
        assert resp.status_code == 200
        body = resp.json()
        task = body["result"]
        assert task["status"]["state"] == "completed"
        # 응답 메시지의 첫 DataPart 에 도메인 결과가 들어있다
        agent_msg = task["history"][-1]
        result_data = agent_msg["parts"][0]["data"]
        assert "node_id" in result_data
        assert "card_id" in result_data
        assert "schedule_id" in result_data
        assert result_data["session_status"] == "completed"

    def test_private_캡처도_completed_Task(self, 클라이언트: TestClient) -> None:
        resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "parts": [
                            {
                                "kind": "data",
                                "data": {
                                    "skill": "capture",
                                    "source_kind": "markdown",
                                    "raw_payload": {"text": "오늘의 묵상"},
                                    "sensitivity": "private",
                                },
                            }
                        ],
                        "messageId": "msg-2",
                        "kind": "message",
                    }
                },
            },
        )
        body = resp.json()
        assert body["result"]["status"]["state"] == "completed"


class Test_잘못된_입력_failed_Task:
    """필수 필드 누락이나 잘못된 source_kind 는 failed Task."""

    def test_source_kind_누락(self, 클라이언트: TestClient) -> None:
        resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "parts": [
                            {
                                "kind": "data",
                                "data": {
                                    "skill": "capture",
                                    "raw_payload": {"text": "메모"},
                                },
                            }
                        ],
                        "messageId": "msg-3",
                        "kind": "message",
                    }
                },
            },
        )
        body = resp.json()
        assert body["result"]["status"]["state"] == "failed"

    def test_잘못된_sensitivity는_failed(self, 클라이언트: TestClient) -> None:
        resp = 클라이언트.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "parts": [
                            {
                                "kind": "data",
                                "data": {
                                    "skill": "capture",
                                    "source_kind": "markdown",
                                    "raw_payload": {"text": "메모"},
                                    "sensitivity": "secret",
                                },
                            }
                        ],
                        "messageId": "msg-4",
                        "kind": "message",
                    }
                },
            },
        )
        body = resp.json()
        assert body["result"]["status"]["state"] == "failed"
