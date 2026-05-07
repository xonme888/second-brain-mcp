"""Capture Orchestrator 통합 테스트 — 7단계 흐름이 인메모리 어댑터로 한 사이클 동작.

가짜 LLM/임베딩과 인메모리 그래프/카드/SRS 로 전체 흐름을 묶어 단언한다.
실제 외부 의존(Anthropic, Neo4j, Chroma) 없이 결정적으로 동작한다.

핵심 단언:
- public 입력은 외부 임베더로, private 입력은 로컬 임베더로 라우팅됨
- 노드/엣지/카드/일정 모두 영속됨
- 유사도 임계 미만이면 엣지 0 (시나리오 D)
- private 입력은 vector 검색 시 cross-leak 없음
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from second_brain.domain.capture_service import (
    CaptureOrchestratorService,
    CaptureRequest,
)
from second_brain.domain.entities import CaptureSessionStatus, SourceKind
from second_brain.infrastructure.card_memory import InMemoryCardRepository
from second_brain.infrastructure.graph_memory import InMemoryKnowledgeGraph
from second_brain.infrastructure.source_markdown import MarkdownNoteAdapter
from second_brain.infrastructure.srs_sm2 import InMemorySrsScheduler
from shared.domain.ports import VectorRecord
from shared.domain.values import NodeId, Vector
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


def _이제() -> datetime:
    """결정적 시각 — 테스트가 wall-clock 의 영향을 받지 않게 고정."""
    return datetime(2026, 5, 8, 10, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def 서비스_조립() -> tuple[CaptureOrchestratorService, dict[str, Any]]:
    """공유 토대 어댑터들을 조립해 서비스와 핸들 dict 를 돌려준다.

    핸들 dict 는 테스트가 어댑터 내부 상태를 단언할 수 있도록 노출한다 (그래프
    노드 수, 카드 수, 임베더 호출 카운트 등).
    """
    ext_embed = FakeExternalEmbedder(model_name="fake-openai", dim=8)
    local_embed = FakeLocalEmbedder(model_name="fake-minilm", dim=8)
    embedding = EmbeddingRouter(external=ext_embed, local=local_embed)

    ext_llm = FakeExternalLLMClient(model_name="fake-anthropic")
    local_llm = FakeLocalLLMClient(model_name="fake-ollama")
    llm = LLMRouter(external=ext_llm, local=local_llm)

    vectors = InMemoryVectorStore()
    graph = InMemoryKnowledgeGraph()
    cards = InMemoryCardRepository()
    srs = InMemorySrsScheduler()

    obsidian = NoopObsidianAdapter()

    service = CaptureOrchestratorService(
        source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
        embedding=embedding,
        vector_store=vectors,
        llm=llm,
        graph=graph,
        cards=cards,
        srs=srs,
        obsidian=obsidian,
        similarity_threshold=0.55,
    )

    return service, {
        "ext_embed": ext_embed,
        "local_embed": local_embed,
        "ext_llm": ext_llm,
        "local_llm": local_llm,
        "vectors": vectors,
        "graph": graph,
        "cards": cards,
        "srs": srs,
        "obsidian": obsidian,
    }


class Test_정상_캡처_흐름_시나리오_A:
    """public 입력 한 건이 7단계 모두 통과해 노드/카드/일정이 영속된다."""

    async def test_단일_캡처_영속_확인(
        self, 서비스_조립: tuple[CaptureOrchestratorService, dict[str, Any]]
    ) -> None:
        # Given
        service, h = 서비스_조립
        req = CaptureRequest(
            source_kind=SourceKind.MARKDOWN,
            raw_payload={"text": "확증편향에 대한 메모. 인지편향의 한 종류이다."},
            declared_sensitivity="public",
        )

        # When
        result = await service.capture(request=req, now=_이제())

        # Then — 영속 카운트
        assert h["graph"].node_count() == 1
        assert h["cards"].count() == 1
        assert h["vectors"].count("public") == 1
        assert h["vectors"].count("private") == 0
        # SRS 일정도 등록됨
        due = await h["srs"].list_due(now=_이제(), limit=10)
        # 초기 일정은 1일 뒤이므로 오늘 due 는 0
        assert len(due) == 0
        # 결과 객체
        assert result.session.status == CaptureSessionStatus.COMPLETED
        assert result.similar_nodes_found == 0  # 첫 캡처라 유사 0
        assert result.edges_created == 0


class Test_연결_발견_시나리오_C:
    """기존에 유사 노드가 있으면 엣지가 자동으로 만들어진다."""

    async def test_유사_노드_발견시_엣지_생성(
        self, 서비스_조립: tuple[CaptureOrchestratorService, dict[str, Any]]
    ) -> None:
        # Given — 같은 텍스트로 첫 캡처
        service, h = 서비스_조립
        text = "확증편향과 메타인지에 대한 깊이 있는 메모"
        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": text},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # When — 같은 텍스트로 두 번째 캡처 → 결정적 임베딩이라 유사도 1.0
        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": text},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # Then — 유사 노드 1개 발견, 엣지 1개 생성
        assert result.similar_nodes_found >= 1
        assert result.edges_created >= 1
        assert h["graph"].edge_count() >= 1


class Test_새로운_영역_시나리오_D:
    """유사도 임계 미만이면 엣지를 만들지 않는다."""

    async def test_다른_텍스트는_엣지_없음(
        self, 서비스_조립: tuple[CaptureOrchestratorService, dict[str, Any]]
    ) -> None:
        # Given — 첫 캡처
        service, h = 서비스_조립
        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "심리학에 대한 첫 메모"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # When — 완전히 다른 텍스트 (해시 기반이라 결정적으로 다른 벡터)
        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "전혀 무관한 다른 주제 여기는 아예 다름"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # Then — 임계 0.55 미만이라 엣지 0
        assert result.edges_created == 0


class Test_민감_캡처_시나리오_B:
    """private 입력은 로컬 임베더로 라우팅되고 외부 호출 0건."""

    async def test_private_입력은_외부_호출_0건(
        self, 서비스_조립: tuple[CaptureOrchestratorService, dict[str, Any]]
    ) -> None:
        # Given
        service, h = 서비스_조립

        # When
        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "오늘의 묵상 — QT"},
                declared_sensitivity="private",
            ),
            now=_이제(),
        )

        # Then — 외부 임베더 호출 0
        assert h["ext_embed"].call_count == 0
        assert h["local_embed"].call_count == 1
        # private 컬렉션에 들어감
        assert h["vectors"].count("private") == 1
        assert h["vectors"].count("public") == 0
        # 노드도 sensitivity=private
        node = await h["graph"].get_node(node_id=result.node_id)
        assert node is not None
        assert node.sensitivity == "private"

    async def test_private와_public_컬렉션_분리(
        self, 서비스_조립: tuple[CaptureOrchestratorService, dict[str, Any]]
    ) -> None:
        # Given — 같은 텍스트를 public/private 양쪽에 캡처
        service, h = 서비스_조립
        text = "동일 본문"
        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": text},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )
        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": text},
                declared_sensitivity="private",
            ),
            now=_이제(),
        )

        # Then — 각 컬렉션에 1건씩
        assert h["vectors"].count("public") == 1
        assert h["vectors"].count("private") == 1


class Test_빈_입력_거부:
    """text 가 없으면 ValueError 로 일찍 막는다."""

    async def test_빈_text는_즉시_실패(
        self, 서비스_조립: tuple[CaptureOrchestratorService, dict[str, Any]]
    ) -> None:
        service, _ = 서비스_조립
        with pytest.raises(ValueError):
            await service.capture(
                request=CaptureRequest(
                    source_kind=SourceKind.MARKDOWN,
                    raw_payload={"text": ""},
                    declared_sensitivity="public",
                ),
                now=_이제(),
            )


class Test_미등록_source_kind:
    """등록되지 않은 source_kind 는 명확한 에러."""

    async def test_웹_캡처는_아직_미등록(
        self, 서비스_조립: tuple[CaptureOrchestratorService, dict[str, Any]]
    ) -> None:
        service, _ = 서비스_조립
        with pytest.raises(ValueError, match="source_kind"):
            await service.capture(
                request=CaptureRequest(
                    source_kind=SourceKind.WEB,
                    raw_payload={"url": "https://example.com"},
                    declared_sensitivity="public",
                ),
                now=_이제(),
            )
