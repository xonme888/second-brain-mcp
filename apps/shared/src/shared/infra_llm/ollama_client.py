"""OllamaLLMClient — 로컬 Ollama 서버를 부르는 LocalLLMClientPort 구현.

Ollama 는 별도 SDK 없이 단순 HTTP API 를 제공한다. httpx 직접 호출이
SDK 보다 가독성과 의존성 측면에서 유리하다.

private 콘텐츠는 반드시 이 클라이언트로만 흘러야 하며, LLMRouter 가 그
정책을 보장한다.
"""

from __future__ import annotations

import httpx


class OllamaLLMClient:
    """LocalLLMClientPort 를 만족하는 로컬 Ollama 클라이언트.

    Ollama 서버가 호스트(또는 docker-compose 의 ollama 서비스) 에서 기동
    중이어야 한다. 미기동/모델 미설치 시 RuntimeError 가 발생하며 자동 외부
    폴백은 절대 하지 않는다 — 본 프로젝트의 핵심 정책.
    """

    def __init__(
        self,
        *,
        base_url: str,
        model_name: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        """베이스 URL (예: http://localhost:11434), 모델명, http 클라이언트를 받는다.

        base_url 의 트레일링 슬래시는 호출 시 정규화한다 — 사용자 .env 입력
        실수에 너그럽게.
        """
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._http = http_client

    @property
    def model_name(self) -> str:
        """현재 모델 식별자 (예: 'llama3.2:3b')."""
        return self._model_name

    async def complete(self, *, prompt: str, max_tokens: int) -> str:
        """Ollama /api/generate 엔드포인트로 호출해 응답 텍스트를 돌려준다.

        스트리밍은 본 단계 범위 외 — stream=False 로 단일 응답을 받는다.
        max_tokens 는 Ollama 의 num_predict 로 매핑한다.
        """
        response = await self._http.post(
            f"{self._base_url}/api/generate",
            json={
                "model": self._model_name,
                "prompt": prompt,
                "stream": False,
                "options": {"num_predict": max_tokens},
            },
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"Ollama API 호출 실패 (status={response.status_code}): "
                f"{response.text[:300]}. Ollama 가 기동 중인지, "
                f"모델 '{self._model_name}' 이 설치되었는지 확인하세요."
            )

        body = response.json()
        # /api/generate 응답: {"response": "...", "done": true, ...}
        return str(body.get("response", ""))
