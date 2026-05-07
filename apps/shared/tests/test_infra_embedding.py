"""EmbeddingRouter 의 sensitivity 분기 동작 계약을 검증한다.

LLMRouter 와 같은 라우팅 정책을 임베딩에도 동일하게 적용한다 — public 텍스트만
외부 임베딩 모델로 보내고, private 은 로컬 모델만 사용한다.
"""

from __future__ import annotations

from shared.domain.ports import EmbeddingPort, EmbeddingRequest
from shared.infra_embedding import (
    EmbeddingRouter,
    FakeExternalEmbedder,
    FakeLocalEmbedder,
)


class Test_sensitivity_분기:
    """sensitivity 보고 외부/로컬 임베딩 모델로 분기한다."""

    async def test_public_은_외부_임베더만_호출(self) -> None:
        # Given
        ext = FakeExternalEmbedder(model_name="fake-openai-3-small", dim=8)
        local = FakeLocalEmbedder(model_name="fake-minilm", dim=8)
        router = EmbeddingRouter(external=ext, local=local)

        # When
        resp = await router.embed(
            request=EmbeddingRequest(text="공개 문장", sensitivity="public")
        )

        # Then
        assert ext.call_count == 1
        assert local.call_count == 0
        assert resp.model_used == "fake-openai-3-small"
        assert resp.vector.dim == 8

    async def test_private_은_로컬_임베더만_호출(self) -> None:
        ext = FakeExternalEmbedder(model_name="fake-openai", dim=4)
        local = FakeLocalEmbedder(model_name="fake-minilm", dim=4)
        router = EmbeddingRouter(external=ext, local=local)

        resp = await router.embed(
            request=EmbeddingRequest(text="비공개", sensitivity="private")
        )

        assert local.call_count == 1
        assert ext.call_count == 0
        assert resp.model_used == "fake-minilm"


class Test_Port_만족:
    """EmbeddingRouter 가 EmbeddingPort 를 만족한다."""

    def test_isinstance_검증(self) -> None:
        router = EmbeddingRouter(
            external=FakeExternalEmbedder(model_name="x", dim=2),
            local=FakeLocalEmbedder(model_name="y", dim=2),
        )
        assert isinstance(router, EmbeddingPort)


class Test_벡터_결정성:
    """같은 입력에 대해 같은 벡터가 나오는지 (검색 안정성 보장)."""

    async def test_같은_텍스트는_같은_벡터(self) -> None:
        local = FakeLocalEmbedder(model_name="fake", dim=4)

        v1 = (await local.embed_text(text="동일 입력")).values
        v2 = (await local.embed_text(text="동일 입력")).values

        assert v1 == v2
