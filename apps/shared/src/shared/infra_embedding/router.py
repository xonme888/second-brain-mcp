"""EmbeddingRouter — sensitivity 분기 임베딩 어댑터.

EmbeddingPort (도메인) 의 1차 구현체. LLMRouter 와 동일한 정책을 임베딩에
적용한다 — public 텍스트는 외부 임베더, private 텍스트는 로컬 임베더만.
"""

from __future__ import annotations

from shared.domain.ports import EmbeddingRequest, EmbeddingResponse
from shared.infra_embedding.embedder_ports import (
    ExternalEmbedderPort,
    LocalEmbedderPort,
)


class EmbeddingRouter:
    """sensitivity 보고 외부/로컬 임베더로 분기하는 어댑터.

    핵심 안전 정책: sensitivity=private 텍스트는 어떤 경우에도 외부 임베딩
    API 로 전송되지 않는다. 라우터의 분기 코드 한 줄이 본 정책의 게이트라
    이 클래스는 의도적으로 작고 단순하게 유지된다.
    """

    def __init__(
        self,
        *,
        external: ExternalEmbedderPort,
        local: LocalEmbedderPort,
    ) -> None:
        """두 임베더를 받아 라우터를 구성한다."""
        self._external = external
        self._local = local

    async def embed(self, *, request: EmbeddingRequest) -> EmbeddingResponse:
        """요청의 sensitivity 에 따라 적절한 임베더로 디스패치한다.

        응답의 model_used 에 실제 사용된 모델 식별자를 박아 라우팅 결과를
        로그/시연에서 추적 가능하게 한다.
        """
        if request.sensitivity == "private":
            vector = await self._local.embed_text(text=request.text)
            return EmbeddingResponse(vector=vector, model_used=self._local.model_name)

        vector = await self._external.embed_text(text=request.text)
        return EmbeddingResponse(vector=vector, model_used=self._external.model_name)
