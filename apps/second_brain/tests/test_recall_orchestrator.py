"""Recall Orchestrator 도메인 + A2A 서버 통합 테스트.

회상 모드 한 사이클 (today → submit_answer) 이 카드 저장소 + SRS 일정 +
평가 함수 위에서 정상 순환하는지 단언한다.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from second_brain.domain.entities import Card
from second_brain.domain.recall_service import RecallOrchestratorService
from second_brain.infrastructure.card_memory import InMemoryCardRepository
from second_brain.infrastructure.srs_sm2 import InMemorySrsScheduler
from second_brain.presentation.recall_orchestrator import (
    create_recall_orchestrator_app,
)
from shared.domain.values import CardId, NodeId


def _이제() -> datetime:
    return datetime(2026, 5, 8, 10, 0, 0, tzinfo=timezone.utc)


def _카드(id_str: str, title: str = "테스트 카드") -> Card:
    return Card(
        id=CardId(id_str),
        node_id=NodeId(f"n-{id_str}"),
        title=title,
        summary=f"{title}의 요약 본문",
        tags=("테스트",),
        sensitivity="public",
        source_uri=None,
        linked_card_ids=(),
        created_by="test",
        created_at=_이제(),
    )


async def _고정_평가기(card: Card, answer: str) -> tuple[str, str]:
    """결정적 더미 평가기 — 답변에 'correct' 가 들어 있으면 correct, 'wrong' 이면 wrong, 그 외 partial."""
    if "correct" in answer.lower():
        return ("correct", "정답")
    if "wrong" in answer.lower():
        return ("wrong", "오답")
    return ("partial", "부분 정답")


@pytest.fixture
def 회상_서비스() -> tuple[RecallOrchestratorService, InMemoryCardRepository, InMemorySrsScheduler]:
    cards = InMemoryCardRepository()
    srs = InMemorySrsScheduler()
    service = RecallOrchestratorService(
        cards=cards, srs=srs, evaluator=_고정_평가기
    )
    return service, cards, srs


# ---------------------------------------------------------------------------
# 도메인 서비스
# ---------------------------------------------------------------------------


class Test_today_조회:
    """today() 가 SRS due 와 카드 본문을 합쳐 돌려준다."""

    async def test_due가_없으면_빈_목록(
        self,
        회상_서비스: tuple[
            RecallOrchestratorService, InMemoryCardRepository, InMemorySrsScheduler
        ],
    ) -> None:
        service, _, _ = 회상_서비스
        items = await service.today(now=_이제())
        assert items == []

    async def test_due_도달한_카드만_반환(
        self,
        회상_서비스: tuple[
            RecallOrchestratorService, InMemoryCardRepository, InMemorySrsScheduler
        ],
    ) -> None:
        # Given — 카드 + 일정 등록 후 시간 진행
        service, cards, srs = 회상_서비스
        await cards.save(card=_카드("c-1"))
        await srs.schedule(card_id=CardId("c-1"), now=_이제())

        # When — 1일 + 1시간 뒤에 조회 (초기 due 가 +1일이라 도달)
        future = _이제() + timedelta(days=1, hours=1)
        items = await service.today(now=future)

        # Then
        assert len(items) == 1
        assert items[0].card.id == CardId("c-1")


class Test_submit_answer_평가:
    """답변 제출이 SM-2 갱신을 적용한다."""

    async def test_correct_면_interval_증가(
        self,
        회상_서비스: tuple[
            RecallOrchestratorService, InMemoryCardRepository, InMemorySrsScheduler
        ],
    ) -> None:
        # Given
        service, cards, srs = 회상_서비스
        await cards.save(card=_카드("c-1"))
        initial = await srs.schedule(card_id=CardId("c-1"), now=_이제())

        # When
        outcome = await service.submit_answer(
            card_id=CardId("c-1"), answer="correct 입니다", now=_이제()
        )

        # Then
        assert outcome.verdict == "correct"
        assert outcome.new_schedule.interval_days >= initial.interval_days

    async def test_wrong_이면_interval_1일로_초기화(
        self,
        회상_서비스: tuple[
            RecallOrchestratorService, InMemoryCardRepository, InMemorySrsScheduler
        ],
    ) -> None:
        # Given — correct 두 번으로 interval 늘려놓고
        service, cards, srs = 회상_서비스
        await cards.save(card=_카드("c-1"))
        await srs.schedule(card_id=CardId("c-1"), now=_이제())
        await service.submit_answer(
            card_id=CardId("c-1"), answer="correct", now=_이제()
        )
        await service.submit_answer(
            card_id=CardId("c-1"), answer="correct", now=_이제()
        )

        # When — wrong
        outcome = await service.submit_answer(
            card_id=CardId("c-1"), answer="wrong 답", now=_이제()
        )

        # Then
        assert outcome.verdict == "wrong"
        assert outcome.new_schedule.interval_days == 1

    async def test_없는_카드는_KeyError(
        self,
        회상_서비스: tuple[
            RecallOrchestratorService, InMemoryCardRepository, InMemorySrsScheduler
        ],
    ) -> None:
        service, _, _ = 회상_서비스
        with pytest.raises(KeyError):
            await service.submit_answer(
                card_id=CardId("없음"), answer="x", now=_이제()
            )


# ---------------------------------------------------------------------------
# A2A 서버 통합
# ---------------------------------------------------------------------------


@pytest.fixture
def 회상_a2a_클라이언트(
    회상_서비스: tuple[
        RecallOrchestratorService, InMemoryCardRepository, InMemorySrsScheduler
    ],
) -> tuple[TestClient, InMemoryCardRepository, InMemorySrsScheduler]:
    service, cards, srs = 회상_서비스
    app = create_recall_orchestrator_app(service=service)
    return TestClient(app), cards, srs


class Test_A2A_today_skill:
    """A2A message/send 로 today skill 호출."""

    def test_빈_목록_응답(
        self,
        회상_a2a_클라이언트: tuple[
            TestClient, InMemoryCardRepository, InMemorySrsScheduler
        ],
    ) -> None:
        client, _, _ = 회상_a2a_클라이언트
        resp = client.post(
            "/",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "parts": [{"kind": "data", "data": {"skill": "today"}}],
                        "messageId": "msg-1",
                        "kind": "message",
                    }
                },
            },
        )
        body = resp.json()
        task = body["result"]
        assert task["status"]["state"] == "completed"
        data = task["history"][-1]["parts"][0]["data"]
        assert data["count"] == 0


class Test_A2A_submit_answer_skill:
    """submit_answer 한 사이클을 HTTP 로 검증."""

    async def test_정상_흐름(
        self,
        회상_a2a_클라이언트: tuple[
            TestClient, InMemoryCardRepository, InMemorySrsScheduler
        ],
    ) -> None:
        client, cards, srs = 회상_a2a_클라이언트
        # Given — 카드 + 일정 등록
        await cards.save(card=_카드("c-1"))
        await srs.schedule(card_id=CardId("c-1"), now=_이제())

        # When
        resp = client.post(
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
                                    "skill": "submit_answer",
                                    "card_id": "c-1",
                                    "answer": "correct 답변입니다",
                                },
                            }
                        ],
                        "messageId": "msg-2",
                        "kind": "message",
                    }
                },
            },
        )

        # Then
        body = resp.json()
        assert body["result"]["status"]["state"] == "completed"
        data = body["result"]["history"][-1]["parts"][0]["data"]
        assert data["verdict"] == "correct"
