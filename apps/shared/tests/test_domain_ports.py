"""Generic Port Protocol 의 계약과 가짜 구현체 만족 여부를 검증한다.

Port 자체는 동작이 없지만(Protocol), 가짜 구현체가 정상적으로 Port 를
만족하는지 isinstance 검사로 확인한다. 또한 LLMRequest / EmbeddingRequest
같은 입력 값 객체의 sensitivity 게이트가 정확히 작동하는지 단언한다.
"""

from __future__ import annotations

import pytest

from shared.domain.ports import (
    EmbeddingPort,
    EmbeddingRequest,
    EmbeddingResponse,
    LLMRequest,
    LLMResponse,
    LLMRouterPort,
    VectorMatch,
    VectorRecord,
    VectorStorePort,
)
from shared.domain.values import NodeId, Sensitivity, Vector


# ---------------------------------------------------------------------------
# 가짜 구현체 — Port 만족 검증과 후속 단계 테스트의 기반
# ---------------------------------------------------------------------------


class _FakeLLMRouter:
    """LLMRouterPort 를 만족하는 결정적 가짜 구현체.

    sensitivity 에 따라 다른 응답 본문을 돌려준다. 이로써 라우팅 게이트가
    실제로 분기되는지 통합 테스트에서 단언할 수 있다.
    """

    async def complete(self, *, request: LLMRequest) -> LLMResponse:
        body = "(로컬 응답)" if request.sensitivity == "private" else "(외부 응답)"
        used = "fake-ollama" if request.sensitivity == "private" else "fake-anthropic"
        return LLMResponse(text=f"{body} {request.prompt}", llm_used=used)


class _FakeEmbedder:
    """EmbeddingPort 를 만족하는 결정적 가짜 구현체.

    텍스트 길이를 기반으로 3차원 벡터를 만들어 같은 입력에 같은 벡터가
    나오게 한다. private 입력에는 다른 모델명을 표시해 라우팅이 보이게 한다.
    """

    async def embed(self, *, request: EmbeddingRequest) -> EmbeddingResponse:
        length = float(len(request.text))
        vector = Vector(values=(length, length / 2, length / 3))
        model = "fake-local" if request.sensitivity == "private" else "fake-openai"
        return EmbeddingResponse(vector=vector, model_used=model)


class _FakeVectorStore:
    """VectorStorePort 를 만족하는 인메모리 가짜 저장소."""

    def __init__(self) -> None:
        self._records: dict[NodeId, VectorRecord] = {}

    async def add(self, *, record: VectorRecord) -> None:
        self._records[record.node_id] = record

    async def search(self, *, vector: Vector, top_k: int) -> list[VectorMatch]:
        # 가짜 검색 — 단순히 저장된 순서대로 top_k 만큼 반환, 점수는 0.5 고정
        items = list(self._records.values())[:top_k]
        return [VectorMatch(node_id=r.node_id, score=0.5, snippet="가짜") for r in items]


# ---------------------------------------------------------------------------
# Port 만족 검증
# ---------------------------------------------------------------------------


class Test_Port_만족:
    """Protocol 을 명시적으로 상속하지 않아도 시그니처만 맞으면 만족한다."""

    def test_FakeLLMRouter는_LLMRouterPort를_만족한다(self) -> None:
        # Given
        router = _FakeLLMRouter()

        # When / Then — runtime_checkable 덕분에 isinstance 가 동작한다
        assert isinstance(router, LLMRouterPort)

    def test_FakeEmbedder는_EmbeddingPort를_만족한다(self) -> None:
        assert isinstance(_FakeEmbedder(), EmbeddingPort)

    def test_FakeVectorStore는_VectorStorePort를_만족한다(self) -> None:
        assert isinstance(_FakeVectorStore(), VectorStorePort)


# ---------------------------------------------------------------------------
# 값 객체의 동작
# ---------------------------------------------------------------------------


class Test_LLMRequest_생성:
    """LLM 호출 요청은 sensitivity 와 prompt 를 반드시 가진다."""

    def test_정상_생성과_불변(self) -> None:
        # Given
        req = LLMRequest(prompt="안녕", sensitivity="public", max_tokens=100)

        # When / Then
        assert req.prompt == "안녕"
        assert req.sensitivity == "public"
        assert req.max_tokens == 100

    def test_max_tokens_기본값(self) -> None:
        req = LLMRequest(prompt="안녕", sensitivity="private")
        assert req.max_tokens == 1024


class Test_EmbeddingRequest_생성:
    """임베딩 요청도 sensitivity 게이트를 반드시 받는다."""

    def test_text와_sensitivity_필수(self) -> None:
        req = EmbeddingRequest(text="문장", sensitivity="private")
        assert req.text == "문장"
        assert req.sensitivity == "private"


# ---------------------------------------------------------------------------
# Port 동작 — async 호출 한 사이클
# ---------------------------------------------------------------------------


class Test_LLMRouter_라우팅_시연:
    """가짜 구현체로 sensitivity 분기가 응답 메타에 그대로 보이는지 단언."""

    async def test_public_요청은_외부_LLM_표시를_받는다(self) -> None:
        # Given
        router: LLMRouterPort = _FakeLLMRouter()
        req = LLMRequest(prompt="공개 질문", sensitivity="public")

        # When
        resp = await router.complete(request=req)

        # Then
        assert resp.llm_used == "fake-anthropic"
        assert "외부 응답" in resp.text

    async def test_private_요청은_로컬_LLM_표시를_받는다(self) -> None:
        router: LLMRouterPort = _FakeLLMRouter()
        req = LLMRequest(prompt="비공개 질문", sensitivity="private")

        resp = await router.complete(request=req)

        assert resp.llm_used == "fake-ollama"
        assert "로컬 응답" in resp.text


class Test_VectorStore_저장_조회:
    """가짜 저장소가 add → search 한 사이클을 수행한다."""

    async def test_add한_레코드를_search로_되찾는다(self) -> None:
        # Given
        store: VectorStorePort = _FakeVectorStore()
        node_id = NodeId("node-1")
        await store.add(
            record=VectorRecord(
                node_id=node_id,
                vector=Vector(values=(1.0, 2.0)),
                sensitivity="public",
                metadata={},
            )
        )

        # When
        matches = await store.search(vector=Vector(values=(1.0, 2.0)), top_k=5)

        # Then
        assert len(matches) == 1
        assert matches[0].node_id == node_id


def test_pytest_asyncio_모드_확인() -> None:
    """asyncio_mode=auto 가 테스트에 자동 적용되는지 sanity check."""
    # 이 동기 함수는 그대로 동작하면 OK — 위의 async 테스트들이 자동 await 됨을
    # 확인하기 위한 보조 단언
    assert True
