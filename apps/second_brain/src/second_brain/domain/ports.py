"""Second Brain 도메인 특수 Port Protocol.

도메인 엔티티(KnowledgeNode, KnowledgeEdge, Card, ReviewSchedule, Source) 를
다루는 Port 들. Generic Port (LLMRouterPort, EmbeddingPort, VectorStorePort)
는 shared.domain.ports 에 정의되어 있고 여기서 import 해서 함께 노출한다.

도메인 레이어가 어떤 인프라/SDK 도 import 하지 않도록 모든 Port 는 표준 라이브러리
와 도메인 엔티티만 사용한다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from second_brain.domain.entities import (
    Card,
    KnowledgeEdge,
    KnowledgeNode,
    ReviewSchedule,
    Source,
    SourceKind,
)
from shared.domain.values import CardId, EdgeType, NodeId, Sensitivity


# ---------------------------------------------------------------------------
# SourceAdapterPort — 입력 소스별 정규화
# ---------------------------------------------------------------------------


@runtime_checkable
class SourceAdapterPort(Protocol):
    """입력 원본을 받아 정규화된 텍스트와 Source 메타로 변환하는 어댑터.

    구현체별 책임:
    - MarkdownNoteAdapter: 인라인 텍스트 → 정규화 (앞뒤 공백 등)
    - WebClipAdapter: URL → readability 본문 추출
    - YoutubeTranscriptAdapter: URL → yt-dlp 자막 추출

    같은 Port 를 공유하므로 오케스트레이터는 어떤 종류의 입력이 들어와도 같은
    인터페이스로 처리한다.
    """

    @property
    def supported_kind(self) -> SourceKind:
        """이 어댑터가 처리할 수 있는 소스 종류."""
        ...

    async def extract(
        self, *, raw_payload: dict, source_id: str, captured_at: datetime
    ) -> tuple[str, Source]:
        """원본을 받아 정규화된 텍스트와 Source 메타를 함께 돌려준다."""
        ...


# ---------------------------------------------------------------------------
# KnowledgeGraphPort — 그래프 저장과 조회
# ---------------------------------------------------------------------------


@runtime_checkable
class KnowledgeGraphPort(Protocol):
    """지식 그래프의 노드/엣지 저장과 조회를 담당하는 어댑터.

    1차 구현은 Neo4jKnowledgeGraphAdapter (bolt + Cypher). 학습/테스트용은
    InMemoryKnowledgeGraphAdapter 가 같은 Port 를 만족한다.

    저장은 항상 upsert 의미 — 같은 id 가 들어오면 새로 만들지 않고 갱신.
    """

    async def upsert_node(self, *, node: KnowledgeNode) -> NodeId:
        """노드를 저장(또는 갱신) 하고 id 를 돌려준다."""
        ...

    async def upsert_edge(self, *, edge: KnowledgeEdge) -> None:
        """엣지를 저장(또는 갱신) 한다.

        같은 (from, to, edge_type) 조합이 있으면 weight 만 갱신한다.
        """
        ...

    async def get_node(self, *, node_id: NodeId) -> KnowledgeNode | None:
        """노드 한 건 조회. 없으면 None."""
        ...

    async def get_neighbors(
        self,
        *,
        node_id: NodeId,
        edge_type: EdgeType | None,
        limit: int,
    ) -> list[KnowledgeNode]:
        """주어진 노드의 이웃을 가중치 내림차순으로 돌려준다.

        edge_type 이 None 이면 모든 타입을 본다. 특정 타입만 보고 싶으면 명시.
        """
        ...


# ---------------------------------------------------------------------------
# CardRepositoryPort — Card 영속
# ---------------------------------------------------------------------------


@runtime_checkable
class CardRepositoryPort(Protocol):
    """Card 의 저장과 조회를 담당하는 어댑터.

    Card 는 KnowledgeNode 와 1:1 이지만 별도 저장소에 둔다 — 카드 본문은 자주
    갱신되고(요약/평가 누적), 그래프 노드는 안정적이다.
    """

    async def save(self, *, card: Card) -> None:
        """카드 한 장을 저장(또는 갱신) 한다."""
        ...

    async def get(self, *, card_id: CardId) -> Card | None:
        """카드 한 장 조회. 없으면 None."""
        ...


# ---------------------------------------------------------------------------
# SrsSchedulerPort — 회상 일정
# ---------------------------------------------------------------------------


@runtime_checkable
class SrsSchedulerPort(Protocol):
    """SM-2 알고리즘 기반 복습 일정 관리 어댑터.

    schedule: 새 카드를 SRS 사이클에 등록 (초기 1일 간격).
    list_due: 오늘까지 due_at 이 도달한 카드 목록.
    record_evaluation: 평가 결과를 받아 ease_factor 와 다음 due_at 갱신.
    """

    async def schedule(
        self, *, card_id: CardId, now: datetime
    ) -> ReviewSchedule:
        """카드를 SRS 에 등록. 이미 있으면 기존 일정 그대로 돌려준다."""
        ...

    async def list_due(self, *, now: datetime, limit: int) -> list[ReviewSchedule]:
        """now 시점 기준으로 due 가 지났거나 같은 카드 일정 목록."""
        ...

    async def record_evaluation(
        self, *, card_id: CardId, verdict: str, now: datetime
    ) -> ReviewSchedule:
        """평가 결과(correct/partial/wrong) 를 받아 SM-2 갱신을 적용.

        verdict 별 SM-2 동작:
        - "correct": ease 유지, interval 곱하기, repetitions 증가
        - "partial": ease 약간 감소, interval 짧게
        - "wrong": ease 감소, interval 1일로 초기화, repetitions 0
        """
        ...
