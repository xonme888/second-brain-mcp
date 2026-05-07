"""OpenAILLMClient — OpenAI Chat Completions API 의 ExternalLLMClientPort 구현.

httpx 직접 호출 — SDK 없이. AnthropicLLMClient 와 같은 패턴이라 라우터에서
교체 가능하다 (ExternalLLMClientPort 만족).

sensitivity=public 콘텐츠만 이 클라이언트로 와야 하며, 라우팅 정책은 LLMRouter
가 보장한다.
"""

from __future__ import annotations

import httpx

# OpenAI Chat Completions API 의 베이스 URL. 모델 이름은 호출 시 명시.
_API_URL = "https://api.openai.com/v1/chat/completions"


class OpenAILLMClient:
    """ExternalLLMClientPort 를 만족하는 OpenAI Chat 외부 클라이언트.

    httpx.AsyncClient 를 외부에서 주입받아 lifespan 으로 관리한다.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        """API 키, 모델 식별자(예: 'gpt-4o-mini'), 외부 주입 http 클라이언트를 받는다."""
        self._api_key = api_key
        self._model_name = model_name
        self._http = http_client

    @property
    def model_name(self) -> str:
        """현재 사용 중인 OpenAI 모델 식별자."""
        return self._model_name

    async def complete(self, *, prompt: str, max_tokens: int) -> str:
        """프롬프트를 Chat Completions API 로 보내고 응답 텍스트를 돌려준다.

        실패는 RuntimeError 로 변환한다. 응답 본문에 status code 와 일부 텍스트를
        포함해 디버깅이 가능하게 한다.
        """
        response = await self._http.post(
            _API_URL,
            headers={
                "authorization": f"Bearer {self._api_key}",
                "content-type": "application/json",
            },
            json={
                "model": self._model_name,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tokens,
            },
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"OpenAI Chat API 호출 실패 (status={response.status_code}): "
                f"{response.text[:300]}"
            )

        body = response.json()
        # Chat Completions 응답 구조:
        # {"choices":[{"message":{"role":"assistant","content":"..."},...}], ...}
        choices = body.get("choices", [])
        if not choices:
            return ""

        message = choices[0].get("message", {})
        return str(message.get("content", ""))
