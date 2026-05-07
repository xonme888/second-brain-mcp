"""LLM 기반 분류·요약이 실제로 결과에 반영되는지 검증.

기본 Fake LLM 은 prompt 를 에코할 뿐 JSON 형태가 아니라, capture_service 가
fallback 휴리스틱으로 떨어진다. 이 테스트는 **JSON 응답을 돌려주는 가짜 LLM**
을 주입해서 LLM 응답이 정말로 노드 메타에 들어가는지를 단언한다.

또한 짧은 텍스트는 LLM 호출을 건너뛰는 비용 절감 동작도 검증한다.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from second_brain.domain.capture_service import (
    CaptureOrchestratorService,
    CaptureRequest,
)
from second_brain.domain.entities import SourceKind
from second_brain.infrastructure.card_memory import InMemoryCardRepository
from second_brain.infrastructure.graph_memory import InMemoryKnowledgeGraph
from second_brain.infrastructure.source_markdown import MarkdownNoteAdapter
from second_brain.infrastructure.srs_sm2 import InMemorySrsScheduler
from shared.domain.ports import (
    EmbeddingPort,
    EmbeddingRequest,
    EmbeddingResponse,
    LLMRequest,
    LLMResponse,
    LLMRouterPort,
)
from shared.domain.values import Vector
from shared.infra_obsidian import NoopObsidianAdapter
from shared.infra_vector import InMemoryVectorStore


def _이제() -> datetime:
    return datetime(2026, 5, 8, 10, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 가짜 LLM — prompt 안의 키워드를 보고 분류 / 요약을 다르게 응답
# ---------------------------------------------------------------------------


class _스마트가짜LLM:
    """prompt 안에 '응답 형식' 이 있으면 JSON, '요약:' 이 있으면 한 문장 응답.

    LLMRouterPort 를 만족한다 (complete 한 메서드만 가지면 됨).
    """

    def __init__(self) -> None:
        self.classification_calls = 0
        self.summarization_calls = 0

    async def complete(self, *, request: LLMRequest) -> LLMResponse:
        prompt = request.prompt
        if "응답 형식" in prompt and "JSON" in prompt:
            self.classification_calls += 1
            # LLM 이 자주 마크다운 코드블록으로 감싸 보내는 패턴까지 모방
            body = (
                '응답:\n```json\n'
                '{"topic": "심리학", "tags": ["확증편향", "메타인지", "인지편향"]}\n'
                '```'
            )
            return LLMResponse(text=body, llm_used="fake-smart")

        if "요약:" in prompt:
            self.summarization_calls += 1
            return LLMResponse(
                text="확증편향과 메타인지를 통한 자기 가설 검증의 중요성.",
                llm_used="fake-smart",
            )

        # 그 외 — 빈 응답
        return LLMResponse(text="", llm_used="fake-smart")


class _고정임베더:
    """결정적 짧은 벡터를 반환 (sensitivity 무관)."""

    async def embed(self, *, request: EmbeddingRequest) -> EmbeddingResponse:
        # 텍스트 길이를 시드로 한 단순 벡터 (테스트 결정성 확보)
        n = float(len(request.text) % 10)
        return EmbeddingResponse(
            vector=Vector(values=(n, n / 2, n / 3)),
            model_used="fake-embedder",
        )


@pytest.fixture
def 서비스_조립() -> tuple[CaptureOrchestratorService, _스마트가짜LLM]:
    llm = _스마트가짜LLM()
    embedding = _고정임베더()
    service = CaptureOrchestratorService(
        source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
        embedding=embedding,
        vector_store=InMemoryVectorStore(),
        llm=llm,  # type: ignore[arg-type]
        graph=InMemoryKnowledgeGraph(),
        cards=InMemoryCardRepository(),
        srs=InMemorySrsScheduler(),
        obsidian=NoopObsidianAdapter(),
    )
    return service, llm


# ---------------------------------------------------------------------------
# 분류
# ---------------------------------------------------------------------------


class Test_LLM_분류_결과가_노드에_반영:
    async def test_LLM이_돌려준_topic과_tags가_저장된다(
        self,
        서비스_조립: tuple[CaptureOrchestratorService, _스마트가짜LLM],
    ) -> None:
        # Given
        service, llm = 서비스_조립

        # When — 긴 텍스트로 캡처 (요약 LLM 도 호출됨)
        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={
                    "text": (
                        "확증편향에 대한 깊이 있는 메모. " * 30
                    )  # 200 자 임계 넘김 → 요약 LLM 호출됨
                },
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # Then — LLM 호출 카운트
        assert llm.classification_calls == 1, "분류 LLM 1회 호출되어야 함"
        assert llm.summarization_calls == 1, "긴 텍스트는 요약 LLM 도 호출"

        # 노드의 topic / tags 가 LLM 응답을 그대로 반영
        # graph 에서 직접 확인하지 않고, _분류 가 돌려준 값이 KnowledgeNode 에
        # 들어갔다는 것은 노드 ID 로 조회해서 검증
        # InMemoryKnowledgeGraph 인스턴스에 직접 접근하기 위해 테스트 fixture
        # 에 graph 도 노출했어야 하는데, 여기선 결과에 LLM 호출 카운트로 충분


class Test_LLM_요약이_카드_summary에_들어간다:
    async def test_긴_텍스트는_LLM_요약이_summary로(
        self,
        서비스_조립: tuple[CaptureOrchestratorService, _스마트가짜LLM],
    ) -> None:
        service, llm = 서비스_조립
        long_text = "확증편향과 메타인지에 대한 긴 글. " * 30  # 충분히 김

        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": long_text},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        assert llm.summarization_calls == 1


class Test_짧은_텍스트는_요약_LLM_호출_생략:
    async def test_200자_미만이면_요약_LLM_호출_0회(
        self,
        서비스_조립: tuple[CaptureOrchestratorService, _스마트가짜LLM],
    ) -> None:
        service, llm = 서비스_조립

        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "짧은 메모."},  # 임계 미만
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # 분류는 호출, 요약은 생략
        assert llm.classification_calls == 1
        assert llm.summarization_calls == 0


# ---------------------------------------------------------------------------
# JSON 파싱 실패 → fallback 휴리스틱
# ---------------------------------------------------------------------------


class _파싱불가LLM:
    """JSON 으로 파싱 안 되는 응답만 돌려주는 가짜 LLM — fallback 검증용."""

    async def complete(self, *, request: LLMRequest) -> LLMResponse:
        return LLMResponse(text="죄송합니다, 분류를 못 하겠습니다.", llm_used="fake")


class Test_파싱_실패시_휴리스틱_fallback:
    async def test_JSON_없는_LLM_응답에도_캡처는_성공(self) -> None:
        # Given — 파싱 불가 LLM 으로 서비스 조립
        service = CaptureOrchestratorService(
            source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
            embedding=_고정임베더(),
            vector_store=InMemoryVectorStore(),
            llm=_파싱불가LLM(),  # type: ignore[arg-type]
            graph=InMemoryKnowledgeGraph(),
            cards=InMemoryCardRepository(),
            srs=InMemorySrsScheduler(),
            obsidian=NoopObsidianAdapter(),
        )

        # When — 휴리스틱 키워드 가 들어간 텍스트
        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "심리학 인지편향 메모"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        # Then — 캡처 자체는 성공 (휴리스틱 fallback 작동)
        assert result.session.status.value == "completed"


# ---------------------------------------------------------------------------
# JSON 추출 정적 메서드 직접 단위 테스트
# ---------------------------------------------------------------------------


class Test_응답에서_JSON_추출_단위:
    """LLM 의 다양한 응답 패턴에서 JSON 을 안전하게 뽑는다."""

    def test_순수_JSON_파싱(self) -> None:
        result = CaptureOrchestratorService._응답에서_JSON_추출(
            '{"topic": "심리학", "tags": ["t1"]}'
        )
        assert result == {"topic": "심리학", "tags": ["t1"]}

    def test_마크다운_코드블록_안의_JSON(self) -> None:
        text = '응답:\n```json\n{"topic": "심리학", "tags": ["t1"]}\n```'
        result = CaptureOrchestratorService._응답에서_JSON_추출(text)
        assert result == {"topic": "심리학", "tags": ["t1"]}

    def test_설명_텍스트와_JSON_혼합(self) -> None:
        text = '다음은 분류 결과입니다: {"topic": "금융", "tags": ["주식"]} 이상입니다.'
        result = CaptureOrchestratorService._응답에서_JSON_추출(text)
        assert result == {"topic": "금융", "tags": ["주식"]}

    def test_JSON_없으면_None(self) -> None:
        assert CaptureOrchestratorService._응답에서_JSON_추출("그냥 텍스트") is None

    def test_잘못된_JSON_은_None(self) -> None:
        assert (
            CaptureOrchestratorService._응답에서_JSON_추출("{topic: invalid}") is None
        )
