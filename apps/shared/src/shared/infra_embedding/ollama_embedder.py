"""OllamaEmbedder — 로컬 Ollama 임베딩 API 의 LocalEmbedderPort 구현.

Ollama 는 LLM 과 같은 서비스로 임베딩도 제공한다 (mxbai-embed-large,
nomic-embed-text 등 모델). private 텍스트는 반드시 이 임베더로만 처리된다.
"""

from __future__ import annotations

import httpx

from shared.domain.values import Vector


class OllamaEmbedder:
    """LocalEmbedderPort 를 만족하는 로컬 Ollama 임베딩 클라이언트."""

    def __init__(
        self,
        *,
        base_url: str,
        model_name: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        """Ollama 베이스 URL, 임베딩 모델명, http 클라이언트를 받는다.

        Ollama 임베딩 모델은 모델별로 차원이 다르다 (mxbai-embed-large=1024 등).
        정확한 차원은 모델 문서를 참조한다.
        """
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._http = http_client

    @property
    def model_name(self) -> str:
        """현재 임베딩 모델 식별자."""
        return self._model_name

    async def embed_text(self, *, text: str) -> Vector:
        """Ollama /api/embeddings 엔드포인트로 호출해 벡터를 돌려준다.

        Ollama API: POST /api/embeddings {"model": ..., "prompt": ...}
        응답: {"embedding": [0.1, 0.2, ...]}
        """
        response = await self._http.post(
            f"{self._base_url}/api/embeddings",
            json={
                "model": self._model_name,
                "prompt": text,
            },
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"Ollama 임베딩 API 호출 실패 (status={response.status_code}): "
                f"{response.text[:300]}. 모델 '{self._model_name}' 이 설치되었는지 확인하세요."
            )

        body = response.json()
        embedding = body.get("embedding", [])
        if not embedding:
            raise RuntimeError("Ollama 임베딩 응답에 embedding 이 비어 있습니다")

        return Vector(values=tuple(float(x) for x in embedding))
