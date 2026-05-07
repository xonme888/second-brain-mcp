"""EmbeddingRouter 가 내부적으로 의존하는 두 임베더 Port.

LLMRouter 의 ExternalLLMClientPort/LocalLLMClientPort 와 같은 결의 분리.
도메인 EmbeddingPort 는 라우터 한 개념을 외부에 제공하고, 여기 두 Port 는
그 내부 부품이다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.domain.values import Vector


@runtime_checkable
class ExternalEmbedderPort(Protocol):
    """외부 임베딩 API 클라이언트 (OpenAI, Cohere 등).

    네트워크 호출, 비용, 잠재적 지연이 있다. sensitivity=public 텍스트만
    이 임베더로 보낸다.
    """

    @property
    def model_name(self) -> str:
        """현재 모델 식별자."""
        ...

    async def embed_text(self, *, text: str) -> Vector:
        """텍스트를 받아 고정 차원 벡터로 변환한다."""
        ...


@runtime_checkable
class LocalEmbedderPort(Protocol):
    """로컬 임베딩 모델 (sentence-transformers 등).

    호스트에서 직접 실행되며 외부 네트워크가 필요 없다. sensitivity=private
    텍스트는 반드시 이 임베더로만 처리된다.
    """

    @property
    def model_name(self) -> str:
        """현재 모델 식별자."""
        ...

    async def embed_text(self, *, text: str) -> Vector:
        """텍스트를 받아 고정 차원 벡터로 변환한다."""
        ...
