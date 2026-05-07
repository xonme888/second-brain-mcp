"""OpenAIEmbedder — OpenAI 임베딩 API 의 ExternalEmbedderPort 구현.

httpx 직접 호출 — SDK 의존성 없이 진행.
sensitivity=public 텍스트만 이 임베더로 와야 한다 (EmbeddingRouter 가 보장).
"""

from __future__ import annotations

import httpx

from shared.domain.values import Vector

_API_URL = "https://api.openai.com/v1/embeddings"


class OpenAIEmbedder:
    """ExternalEmbedderPort 를 만족하는 OpenAI 임베딩 클라이언트."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        """API 키, 모델명, 외부 주입 http 클라이언트를 받는다.

        OpenAI 의 text-embedding-3-small / text-embedding-3-large 등이 흔한
        선택지. 차원은 모델별로 고정 (small=1536, large=3072).
        """
        self._api_key = api_key
        self._model_name = model_name
        self._http = http_client

    @property
    def model_name(self) -> str:
        """현재 모델 식별자."""
        return self._model_name

    async def embed_text(self, *, text: str) -> Vector:
        """텍스트를 OpenAI 임베딩 API 로 보내고 Vector 로 변환해 돌려준다."""
        response = await self._http.post(
            _API_URL,
            headers={
                "authorization": f"Bearer {self._api_key}",
                "content-type": "application/json",
            },
            json={
                "model": self._model_name,
                "input": text,
            },
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"OpenAI 임베딩 API 호출 실패 (status={response.status_code}): "
                f"{response.text[:300]}"
            )

        body = response.json()
        # 응답 구조: {"data": [{"embedding": [0.1, 0.2, ...], "index": 0}], ...}
        data = body.get("data", [])
        if not data:
            raise RuntimeError("OpenAI 임베딩 응답에 data 가 비어 있습니다")

        embedding = data[0].get("embedding", [])
        if not embedding:
            raise RuntimeError("OpenAI 임베딩 응답에 embedding 값이 없습니다")

        return Vector(values=tuple(float(x) for x in embedding))
