"""Second Brain 도메인 엔티티의 불변식·생성 규칙·관계 모델링 검증.

엔티티는 dataclass(frozen=True) 기반의 순수 값 객체로 모델링된다 — 도메인은
가변 ORM 모델이 아니라 명시적 갱신(replace) 패턴으로 변경을 표현한다.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone

import pytest

from second_brain.domain.entities import (
    Card,
    CaptureSession,
    CaptureSessionStatus,
    KnowledgeEdge,
    KnowledgeNode,
    ReviewSchedule,
    Source,
    SourceKind,
)
from shared.domain.values import CardId, EdgeId, EdgeType, NodeId, Sensitivity


def _이제() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Source
# ---------------------------------------------------------------------------


class Test_Source_생성:
    """Source 는 입력 원본의 메타를 담는 불변 객체."""

    def test_youtube_source_정상_생성(self) -> None:
        s = Source(
            id="src-1",
            kind=SourceKind.YOUTUBE,
            uri="https://youtu.be/abc",
            captured_at=_이제(),
        )
        assert s.kind == SourceKind.YOUTUBE
        assert s.uri == "https://youtu.be/abc"

    def test_markdown_source는_uri_없이_가능(self) -> None:
        s = Source(
            id="src-2", kind=SourceKind.MARKDOWN, uri=None, captured_at=_이제()
        )
        assert s.uri is None

    def test_빈_id는_거부(self) -> None:
        with pytest.raises(ValueError):
            Source(id="", kind=SourceKind.MARKDOWN, uri=None, captured_at=_이제())


# ---------------------------------------------------------------------------
# KnowledgeNode
# ---------------------------------------------------------------------------


class Test_KnowledgeNode_생성:
    """노드는 sensitivity 를 항상 가진다 — 라우팅 게이트의 1차 표지."""

    def test_정상_생성(self) -> None:
        node = KnowledgeNode(
            id=NodeId("n-1"),
            title="확증편향",
            summary="자기 가설에 부합하는 정보만 받아들이는 경향",
            topic="심리학",
            tags=("심리학", "인지편향"),
            sensitivity="public",
            source_id="src-1",
            created_at=_이제(),
        )
        assert node.id == NodeId("n-1")
        assert node.tags == ("심리학", "인지편향")

    def test_빈_제목은_거부(self) -> None:
        with pytest.raises(ValueError):
            KnowledgeNode(
                id=NodeId("n-1"),
                title="",
                summary="요약",
                topic="t",
                tags=(),
                sensitivity="public",
                source_id="src-1",
                created_at=_이제(),
            )

    def test_불변(self) -> None:
        node = _노드_생성()
        with pytest.raises(FrozenInstanceError):
            node.title = "변경"  # type: ignore[misc]

    def test_replace_로_갱신_표현(self) -> None:
        node = _노드_생성()
        updated = replace(node, summary="갱신된 요약")
        assert updated.summary == "갱신된 요약"
        assert node.summary != updated.summary  # 원본 불변


# ---------------------------------------------------------------------------
# KnowledgeEdge
# ---------------------------------------------------------------------------


class Test_KnowledgeEdge_불변식:
    """엣지의 가중치는 0~1, 자기 자신을 향할 수 없다."""

    def test_가중치_0과_1은_허용(self) -> None:
        e1 = KnowledgeEdge(
            id=EdgeId("e1"),
            from_node_id=NodeId("a"),
            to_node_id=NodeId("b"),
            edge_type=EdgeType.RELATED,
            weight=0.0,
            created_at=_이제(),
        )
        e2 = KnowledgeEdge(
            id=EdgeId("e2"),
            from_node_id=NodeId("a"),
            to_node_id=NodeId("b"),
            edge_type=EdgeType.RELATED,
            weight=1.0,
            created_at=_이제(),
        )
        assert e1.weight == 0.0
        assert e2.weight == 1.0

    def test_가중치_범위_초과는_거부(self) -> None:
        with pytest.raises(ValueError):
            KnowledgeEdge(
                id=EdgeId("e"),
                from_node_id=NodeId("a"),
                to_node_id=NodeId("b"),
                edge_type=EdgeType.RELATED,
                weight=1.5,
                created_at=_이제(),
            )

    def test_자기_자신을_가리키는_엣지_거부(self) -> None:
        with pytest.raises(ValueError):
            KnowledgeEdge(
                id=EdgeId("e"),
                from_node_id=NodeId("a"),
                to_node_id=NodeId("a"),
                edge_type=EdgeType.RELATED,
                weight=0.5,
                created_at=_이제(),
            )


# ---------------------------------------------------------------------------
# Card
# ---------------------------------------------------------------------------


class Test_Card는_ExportableCard_만족:
    """Card 가 Obsidian export 가능 카드의 구조를 만족한다."""

    def test_ExportableCard_isinstance(self) -> None:
        from shared.infra_obsidian import ExportableCard

        card = _카드_생성()
        assert isinstance(card, ExportableCard)

    def test_연결된_카드_id_목록(self) -> None:
        card = Card(
            id=CardId("c-1"),
            node_id=NodeId("n-1"),
            title="제목",
            summary="요약",
            tags=("t1",),
            sensitivity="public",
            source_uri=None,
            linked_card_ids=("c-2", "c-3"),
            created_by="curator-agent",
            created_at=_이제(),
        )
        # ExportableCard 가 요구하는 list 형 — tuple 자동 호환
        assert list(card.linked_card_ids) == ["c-2", "c-3"]


# ---------------------------------------------------------------------------
# ReviewSchedule (SM-2)
# ---------------------------------------------------------------------------


class Test_ReviewSchedule_초기상태:
    """SM-2 초기 상태는 ease=2.5, interval=1 일."""

    def test_초기_생성(self) -> None:
        sched = ReviewSchedule.initial(
            id="rs-1", card_id=CardId("c-1"), now=_이제()
        )
        assert sched.ease_factor == pytest.approx(2.5)
        assert sched.interval_days == 1
        assert sched.repetitions == 0


# ---------------------------------------------------------------------------
# CaptureSession
# ---------------------------------------------------------------------------


class Test_CaptureSession_상태_전이:
    """status 가 의도된 전이만 허용한다."""

    def test_초기_상태는_extracting(self) -> None:
        session = CaptureSession.start(
            id="sess-1", source_id="src-1", sensitivity="public", now=_이제()
        )
        assert session.status == CaptureSessionStatus.EXTRACTING

    def test_advance로_다음_단계_전이(self) -> None:
        s0 = CaptureSession.start(
            id="sess-1", source_id="src-1", sensitivity="public", now=_이제()
        )
        s1 = s0.advance_to(CaptureSessionStatus.CLASSIFYING)
        s2 = s1.advance_to(CaptureSessionStatus.COMPLETED, finished_at=_이제())

        assert s1.status == CaptureSessionStatus.CLASSIFYING
        assert s2.status == CaptureSessionStatus.COMPLETED
        assert s2.finished_at is not None

    def test_completed_에서_더_전이는_거부(self) -> None:
        s = CaptureSession.start(
            id="sess-1", source_id="src-1", sensitivity="public", now=_이제()
        )
        s_done = s.advance_to(CaptureSessionStatus.COMPLETED, finished_at=_이제())
        with pytest.raises(ValueError):
            s_done.advance_to(CaptureSessionStatus.CURATING)


# ---------------------------------------------------------------------------
# 헬퍼
# ---------------------------------------------------------------------------


def _노드_생성(sensitivity: Sensitivity = "public") -> KnowledgeNode:
    return KnowledgeNode(
        id=NodeId("n-test"),
        title="테스트 노드",
        summary="테스트 요약",
        topic="테스트",
        tags=("t1",),
        sensitivity=sensitivity,
        source_id="src-test",
        created_at=_이제(),
    )


def _카드_생성() -> Card:
    return Card(
        id=CardId("c-test"),
        node_id=NodeId("n-test"),
        title="테스트 카드",
        summary="테스트 요약",
        tags=("t1",),
        sensitivity="public",
        source_uri="https://example.com",
        linked_card_ids=(),
        created_by="curator-agent",
        created_at=_이제(),
    )
