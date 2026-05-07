"""LLM 기반 typed edge 분류가 실제로 그래프 엣지에 반영되는지 검증.

LLM 이 새 노드와 기존 후보들 사이의 관계를 IS_A / EXTENDS / CONTRADICTS /
TAUGHT_BY / RELATED 중 하나로 분류해 주면, 캡처 흐름이 그 결과를
KnowledgeEdge.edge_type 에 박는다.

LLM 분류가 실패하거나 알 수 없는 타입을 주면 기본값 RELATED 로 fallback.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from second_brain.domain.capture_service import (
    CaptureOrchestratorService,
    CaptureRequest,
)
from second_brain.domain.entities import KnowledgeNode, SourceKind
from second_brain.infrastructure.card_memory import InMemoryCardRepository
from second_brain.infrastructure.graph_memory import InMemoryKnowledgeGraph
from second_brain.infrastructure.source_markdown import MarkdownNoteAdapter
from second_brain.infrastructure.srs_sm2 import InMemorySrsScheduler
from shared.domain.ports import (
    EmbeddingRequest,
    EmbeddingResponse,
    LLMRequest,
    LLMResponse,
    VectorRecord,
)
from shared.domain.values import EdgeType, NodeId, Vector
from shared.infra_obsidian import NoopObsidianAdapter
from shared.infra_vector import InMemoryVectorStore


def _이제() -> datetime:
    return datetime(2026, 5, 8, 10, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 가짜 LLM — prompt 종류에 따라 응답 분기, 호출 카운트 노출
# ---------------------------------------------------------------------------


class _프로그래머블LLM:
    """prompt 안의 키워드를 보고 결정적 응답을 돌려주는 가짜 LLM.

    분류 / 요약 / 엣지 분류 세 종류 프롬프트 각각에 적절한 JSON / 텍스트.
    edge_type_for_each 인자로 엣지 분류 응답을 테스트별로 커스터마이즈한다.
    """

    def __init__(self, *, edge_type_for_each: list[tuple[str, str]] | None = None) -> None:
        """edge_type_for_each: [(to_id, edge_type), ...] 리스트.

        엣지 분류 호출 시 이 목록을 그대로 JSON 으로 응답한다 (None 이면 빈 리스트).
        """
        self.classification_calls = 0
        self.summarization_calls = 0
        self.edge_classification_calls = 0
        self._edge_responses = edge_type_for_each or []

    async def complete(self, *, request: LLMRequest) -> LLMResponse:
        prompt = request.prompt

        # 엣지 분류 — 가장 특이한 키워드로 식별
        if "엣지" in prompt or '"edges"' in prompt or "기존 유사 노드 후보" in prompt:
            self.edge_classification_calls += 1
            edges_json = ", ".join(
                f'{{"to_id": "{to_id}", "edge_type": "{et}"}}'
                for to_id, et in self._edge_responses
            )
            return LLMResponse(
                text=f'{{"edges": [{edges_json}]}}',
                llm_used="fake-prog",
            )

        # 분류 — '응답 형식' 과 'JSON' 둘 다 포함
        if "응답 형식" in prompt and "JSON" in prompt:
            self.classification_calls += 1
            return LLMResponse(
                text='{"topic": "심리학", "tags": ["t1"]}',
                llm_used="fake-prog",
            )

        # 요약
        if "요약:" in prompt:
            self.summarization_calls += 1
            return LLMResponse(text="요약문.", llm_used="fake-prog")

        return LLMResponse(text="", llm_used="fake-prog")


class _고정임베더:
    async def embed(self, *, request: EmbeddingRequest) -> EmbeddingResponse:
        return EmbeddingResponse(
            vector=Vector(values=(1.0, 0.0, 0.0)), model_used="fake"
        )


async def _기존_노드_시드(
    graph: InMemoryKnowledgeGraph,
    vectors: InMemoryVectorStore,
    *,
    node_id: str,
    title: str = "확증편향",
    summary: str = "기존 노드 발췌",
) -> None:
    """그래프와 벡터 스토어에 미리 노드 한 건을 박아 둔다 — search 결과로 잡히게."""
    nid = NodeId(node_id)
    await graph.upsert_node(
        node=KnowledgeNode(
            id=nid,
            title=title,
            summary=summary,
            topic="심리학",
            tags=("심리학",),
            sensitivity="public",
            source_id="src-existing",
            created_at=_이제(),
        )
    )
    await vectors.add(
        record=VectorRecord(
            node_id=nid,
            vector=Vector(values=(1.0, 0.0, 0.0)),  # 새 캡처와 같은 벡터 → 유사도 1.0
            sensitivity="public",
            metadata={"snippet": summary},
        )
    )


# ---------------------------------------------------------------------------
# 단언
# ---------------------------------------------------------------------------


class Test_LLM_엣지_분류가_엣지_타입에_반영:
    """LLM 이 IS_A 로 분류했으면 KnowledgeEdge.edge_type 도 IS_A."""

    async def test_IS_A_로_분류된_엣지가_그래프에_저장(self) -> None:
        # Given
        graph = InMemoryKnowledgeGraph()
        vectors = InMemoryVectorStore()
        await _기존_노드_시드(graph, vectors, node_id="n-existing-1")

        llm = _프로그래머블LLM(
            edge_type_for_each=[("n-existing-1", "IS_A")]
        )
        service = CaptureOrchestratorService(
            source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
            embedding=_고정임베더(),
            vector_store=vectors,
            llm=llm,  # type: ignore[arg-type]
            graph=graph,
            cards=InMemoryCardRepository(),
            srs=InMemorySrsScheduler(),
            obsidian=NoopObsidianAdapter(),
        )

        # When
        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "확증편향"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # Then — 엣지 1개 생성, 타입 IS_A
        assert result.edges_created == 1
        assert llm.edge_classification_calls == 1
        # 엣지가 그래프에 들어갔는지
        neighbors = await graph.get_neighbors(
            node_id=NodeId("n-existing-1"), edge_type=EdgeType.IS_A, limit=10
        )
        assert any(n.id == result.node_id for n in neighbors), (
            "새 노드가 IS_A 엣지로 기존 노드와 연결되어야 함"
        )

    async def test_여러_후보를_각각_다른_타입으로_분류(self) -> None:
        # Given — 기존 노드 두 개
        graph = InMemoryKnowledgeGraph()
        vectors = InMemoryVectorStore()
        await _기존_노드_시드(graph, vectors, node_id="n-A", title="기존 A")
        await _기존_노드_시드(graph, vectors, node_id="n-B", title="기존 B")

        # LLM 응답: A 와는 IS_A, B 와는 EXTENDS
        llm = _프로그래머블LLM(
            edge_type_for_each=[("n-A", "IS_A"), ("n-B", "EXTENDS")]
        )
        service = CaptureOrchestratorService(
            source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
            embedding=_고정임베더(),
            vector_store=vectors,
            llm=llm,  # type: ignore[arg-type]
            graph=graph,
            cards=InMemoryCardRepository(),
            srs=InMemorySrsScheduler(),
            obsidian=NoopObsidianAdapter(),
        )

        # When
        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "새 노드"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # Then — 엣지 2개, 각각 다른 타입
        assert result.edges_created == 2
        # IS_A 로 연결된 이웃에 n-A 만
        is_a_neighbors = await graph.get_neighbors(
            node_id=result.node_id, edge_type=EdgeType.IS_A, limit=10
        )
        is_a_ids = {n.id for n in is_a_neighbors}
        assert NodeId("n-A") in is_a_ids
        assert NodeId("n-B") not in is_a_ids

        # EXTENDS 로 연결된 이웃에 n-B 만
        extends_neighbors = await graph.get_neighbors(
            node_id=result.node_id, edge_type=EdgeType.EXTENDS, limit=10
        )
        ext_ids = {n.id for n in extends_neighbors}
        assert NodeId("n-B") in ext_ids
        assert NodeId("n-A") not in ext_ids


class Test_엣지_없을_때_LLM_호출_생략:
    """후보 노드가 0개면 엣지 분류 LLM 도 호출 안 한다 — 비용 절감."""

    async def test_빈_vector_store는_엣지_분류_호출_0(self) -> None:
        graph = InMemoryKnowledgeGraph()
        vectors = InMemoryVectorStore()  # 비어있음
        llm = _프로그래머블LLM()

        service = CaptureOrchestratorService(
            source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
            embedding=_고정임베더(),
            vector_store=vectors,
            llm=llm,  # type: ignore[arg-type]
            graph=graph,
            cards=InMemoryCardRepository(),
            srs=InMemorySrsScheduler(),
            obsidian=NoopObsidianAdapter(),
        )

        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "첫 캡처"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        assert llm.edge_classification_calls == 0
        assert llm.classification_calls == 1  # 분류는 호출됨


class Test_LLM_미분류_엣지는_RELATED_fallback:
    """LLM 응답에서 누락된 후보는 RELATED 로 들어간다."""

    async def test_LLM이_빈_edges_돌려주면_모두_RELATED(self) -> None:
        graph = InMemoryKnowledgeGraph()
        vectors = InMemoryVectorStore()
        await _기존_노드_시드(graph, vectors, node_id="n-existing-1")

        llm = _프로그래머블LLM(edge_type_for_each=[])  # 빈 응답

        service = CaptureOrchestratorService(
            source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
            embedding=_고정임베더(),
            vector_store=vectors,
            llm=llm,  # type: ignore[arg-type]
            graph=graph,
            cards=InMemoryCardRepository(),
            srs=InMemorySrsScheduler(),
            obsidian=NoopObsidianAdapter(),
        )

        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "새 노드"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        assert result.edges_created == 1
        related_neighbors = await graph.get_neighbors(
            node_id=NodeId("n-existing-1"),
            edge_type=EdgeType.RELATED,
            limit=10,
        )
        assert any(n.id == result.node_id for n in related_neighbors)


class Test_알수없는_edge_type은_무시:
    """LLM 이 'UNKNOWN' 같은 정의되지 않은 타입을 주면 무시 → RELATED fallback."""

    async def test_정의되지_않은_타입은_RELATED로(self) -> None:
        graph = InMemoryKnowledgeGraph()
        vectors = InMemoryVectorStore()
        await _기존_노드_시드(graph, vectors, node_id="n-existing-1")

        llm = _프로그래머블LLM(
            edge_type_for_each=[("n-existing-1", "MADE_UP_TYPE")]
        )

        service = CaptureOrchestratorService(
            source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
            embedding=_고정임베더(),
            vector_store=vectors,
            llm=llm,  # type: ignore[arg-type]
            graph=graph,
            cards=InMemoryCardRepository(),
            srs=InMemorySrsScheduler(),
            obsidian=NoopObsidianAdapter(),
        )

        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "새 노드"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # MADE_UP_TYPE 무시 → RELATED 로 fallback
        related_neighbors = await graph.get_neighbors(
            node_id=NodeId("n-existing-1"),
            edge_type=EdgeType.RELATED,
            limit=10,
        )
        assert any(n.id == result.node_id for n in related_neighbors)
