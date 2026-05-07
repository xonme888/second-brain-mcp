"""AnthropicLLMClient — Anthropic Claude 클라우드 API 를 부르는 외부 LLM 클라이언트.

본 프로젝트는 Anthropic SDK 를 끌어들이지 않고 httpx 로 직접 REST API 를
호출한다 — 의존성을 최소화하고 무엇이 일어나는지 가독성을 높인다 (학습/포트
폴리오 문맥에서 SDK 추상화는 오히려 학습 가치 감소).

ExternalLLMClientPort 를 만족한다. sensitivity=public 콘텐츠만 이 클라이언트로
와야 하며, 라우팅 정책 위반이 없는지는 LLMRouter 가 보장한다.
"""

from __future__ import annotations

import httpx

# Anthropic Messages API 의 베이스 URL 과 표준 헤더 키들. 변경 가능성이 낮다.
_API_URL = "https://api.anthropic.com/v1/messages"
_API_VERSION = "2023-06-01"


class AnthropicLLMClient:
    """ExternalLLMClientPort 를 만족하는 Anthropic Claude 외부 클라이언트.

    httpx.AsyncClient 를 외부에서 주입받아 lifespan 으로 관리한다 — 어댑터가
    클라이언트 생성/소멸을 책임지지 않으므로 테스트에서 MockTransport 를
    쉽게 끼울 수 있다.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        http_client: httpx.AsyncClient,
    ) -> None:
        """API 키와 모델 식별자, 외부에서 주입된 http 클라이언트를 받는다.

        api_key 는 본 단계에서 평문으로 받는다 — 본인 로컬 단일 사용자 환경
        가정이라 별도 비밀 관리가 없다. 운영 배포 시에는 secret manager 로
        교체된다.
        """
        self._api_key = api_key
        self._model_name = model_name
        self._http = http_client

    @property
    def model_name(self) -> str:
        """현재 사용 중인 Claude 모델 식별자 (예: 'claude-haiku-4-5-20251001')."""
        return self._model_name

    async def complete(self, *, prompt: str, max_tokens: int) -> str:
        """프롬프트를 Anthropic Messages API 로 보내고 응답 텍스트를 돌려준다.

        실패는 RuntimeError 로 변환한다 — 호출자(LLMRouter) 는 어떤 종류의
        외부 실패인지 자세히 알 필요가 없다. 단, 에러 메시지에는 status code
        와 응답 본문 일부를 포함해 디버깅이 가능하게 한다.
        """
        response = await self._http.post(
            _API_URL,
            headers={
                "x-api-key": self._api_key,
                "anthropic-version": _API_VERSION,
                "content-type": "application/json",
            },
            json={
                "model": self._model_name,
                "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": prompt}],
            },
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"Anthropic API 호출 실패 (status={response.status_code}): "
                f"{response.text[:300]}"
            )

        body = response.json()
        # Anthropic Messages API 응답 구조: {"content": [{"type":"text","text":"..."}], ...}
        # 첫 번째 text 블록을 가져온다 — 다중 블록 응답은 본 단계 범위 외.
        content_blocks = body.get("content", [])
        for block in content_blocks:
            if block.get("type") == "text":
                return str(block.get("text", ""))

        # text 블록이 하나도 없으면 빈 문자열 — 정책상 RuntimeError 보다 빈 응답이 안전
        return ""
