"""Second Brain 도메인 엔티티 — 모두 frozen 값 객체.

엔티티 변경은 dataclasses.replace 로 새 인스턴스를 만들어 표현한다. 이는
인메모리 갱신과 영속(저장소) 갱신을 분리해 도메인 로직을 외부 상태에서
독립시킨다.

shared.domain.values 의 공통 타입 (NodeId, CardId, EdgeId, Sensitivity,
EdgeType) 을 사용하며, 인프라/SDK 어떤 것도 import 하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum

from shared.domain.values import CardId, EdgeId, EdgeType, NodeId, Sensitivity

# ---------------------------------------------------------------------------
# Source — 입력 원본 메타
# ---------------------------------------------------------------------------


class SourceKind(str, Enum):
    """입력 소스의 종류 — Adapter 선택의 키."""

    MARKDOWN = "markdown"
    """일기, QT, 메모, 생각 정리 — MarkdownNoteAdapter 가 처리."""

    WEB = "web"
    """웹 클립 / 자료 조사 — WebClipAdapter 가 처리."""

    YOUTUBE = "youtube"
    """유튜브 영상 — YoutubeTranscriptAdapter 가 자막 추출."""


@dataclass(frozen=True, slots=True)
class Source:
    """입력 원본 메타 한 건.

    uri 는 url 이나 파일 경로 등 외부 식별자. markdown 같이 inline 입력이라
    별도 식별자가 없으면 None.
    """

    id: str
    kind: SourceKind
    uri: str | None
    captured_at: datetime

    def __post_init__(self) -> None:
        """식별자가 빈 문자열이면 의미가 없으므로 즉시 거부."""
        if not self.id:
            raise ValueError("Source.id 는 비어 있을 수 없다")


# ---------------------------------------------------------------------------
# CaptureSession — 캡처 한 사이클의 상태 추적
# ---------------------------------------------------------------------------


class CaptureSessionStatus(str, Enum):
    """캡처 한 사이클이 거치는 단계.

    상태 전이는 정해진 순서를 대체로 따르나, advance_to 는 "앞으로 가는"
    전이만 허용하고 completed/failed 도달 후의 전이는 거부한다.
    """

    EXTRACTING = "extracting"
    CLASSIFYING = "classifying"
    EMBEDDING = "embedding"
    SEARCHING = "searching"
    CURATING = "curating"
    PERSISTING = "persisting"
    COMPLETED = "completed"
    FAILED = "failed"


_단계_순서 = [
    CaptureSessionStatus.EXTRACTING,
    CaptureSessionStatus.CLASSIFYING,
    CaptureSessionStatus.EMBEDDING,
    CaptureSessionStatus.SEARCHING,
    CaptureSessionStatus.CURATING,
    CaptureSessionStatus.PERSISTING,
    CaptureSessionStatus.COMPLETED,
]


@dataclass(frozen=True, slots=True)
class CaptureSession:
    """캡처 한 사이클의 상태와 시간 정보를 담는 값 객체.

    상태 전이는 advance_to 메서드로만 표현하며 새 인스턴스를 돌려준다.
    """

    id: str
    source_id: str
    sensitivity: Sensitivity
    status: CaptureSessionStatus
    started_at: datetime
    finished_at: datetime | None = None

    @classmethod
    def start(
        cls, *, id: str, source_id: str, sensitivity: Sensitivity, now: datetime
    ) -> "CaptureSession":
        """캡처 사이클을 EXTRACTING 단계로 시작한다."""
        return cls(
            id=id,
            source_id=source_id,
            sensitivity=sensitivity,
            status=CaptureSessionStatus.EXTRACTING,
            started_at=now,
        )

    def advance_to(
        self,
        next_status: CaptureSessionStatus,
        *,
        finished_at: datetime | None = None,
    ) -> "CaptureSession":
        """다음 단계로 전이한 새 세션 인스턴스를 돌려준다.

        terminal 상태(COMPLETED/FAILED) 에 이미 도달했으면 더 전이할 수 없다.
        FAILED 로의 전이는 어느 단계에서든 가능하다 (조기 실패).
        """
        if self.status in (
            CaptureSessionStatus.COMPLETED,
            CaptureSessionStatus.FAILED,
        ):
            raise ValueError(
                f"이미 종료된 세션({self.status})에서 다른 상태({next_status})로 전이 불가"
            )

        return replace(self, status=next_status, finished_at=finished_at)


# ---------------------------------------------------------------------------
# KnowledgeNode / KnowledgeEdge — 지식 그래프
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KnowledgeNode:
    """지식 그래프의 한 노드.

    sensitivity 는 노드 생성 시 결정되며 변경되지 않는다 — public/private
    노드는 별도 컬렉션에 영속되며 검색 게이트의 표지가 된다.
    """

    id: NodeId
    title: str
    summary: str
    topic: str
    tags: tuple[str, ...]
    sensitivity: Sensitivity
    source_id: str
    created_at: datetime
    embedding_ref: str | None = None

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("KnowledgeNode.title 은 비어 있을 수 없다")


@dataclass(frozen=True, slots=True)
class KnowledgeEdge:
    """두 노드 사이의 typed 의미 관계.

    같은 노드를 from/to 로 가질 수 없으며 weight 는 0~1 범위로 강제된다.
    가중치는 보통 임베딩 유사도에서 유도되지만 도메인 차원에서는 단순한
    "관계 강도" 추상 값이다.
    """

    id: EdgeId
    from_node_id: NodeId
    to_node_id: NodeId
    edge_type: EdgeType
    weight: float
    created_at: datetime

    def __post_init__(self) -> None:
        if self.from_node_id == self.to_node_id:
            raise ValueError("KnowledgeEdge 는 자기 자신을 가리킬 수 없다")
        if not 0.0 <= self.weight <= 1.0:
            raise ValueError(
                f"KnowledgeEdge.weight 는 0~1 범위여야 한다 (받은 값: {self.weight})"
            )


# ---------------------------------------------------------------------------
# Card — curator 가 만든 요약 카드
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Card:
    """KnowledgeNode 와 1:1 로 연결된, 사람이 읽기 좋은 요약 카드.

    Obsidian export 의 직접 대상이며 회상 모드에서 출제 단위가 된다. 이
    클래스는 shared.infra_obsidian.ExportableCard 구조를 자동으로 만족시킨다
    — 어댑터가 Card 를 직접 import 하지 않고 Protocol 로만 받는다.
    """

    id: CardId
    node_id: NodeId
    title: str
    summary: str
    tags: tuple[str, ...]
    sensitivity: Sensitivity
    source_uri: str | None
    linked_card_ids: tuple[str, ...]
    created_by: str
    created_at: datetime


# ---------------------------------------------------------------------------
# ReviewSchedule — SM-2 알고리즘 상태
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReviewSchedule:
    """카드 한 장의 SM-2 복습 일정 상태.

    SM-2 의 핵심 변수: ease_factor (응답 정확도에 따른 간격 곱셈자),
    interval_days (다음 복습까지 간격), repetitions (성공 연속 회수).
    상세 grade 갱신 로직은 srs_sm2 Adapter 에서 다룬다 — 도메인은 상태 표상만.
    """

    id: str
    card_id: CardId
    due_at: datetime
    ease_factor: float
    interval_days: int
    repetitions: int
    last_reviewed_at: datetime | None = None

    @classmethod
    def initial(
        cls, *, id: str, card_id: CardId, now: datetime
    ) -> "ReviewSchedule":
        """SM-2 초기 상태 — ease 2.5, 1일 간격, 0회 복습.

        다음 복습 시각은 now + 1 day. 시간 더하기는 도메인 단계에서는 단순화 —
        실제 캘린더 계산은 Adapter 가 책임진다.
        """
        from datetime import timedelta

        return cls(
            id=id,
            card_id=card_id,
            due_at=now + timedelta(days=1),
            ease_factor=2.5,
            interval_days=1,
            repetitions=0,
        )
