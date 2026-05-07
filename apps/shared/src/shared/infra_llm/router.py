"""LLMRouter — sensitivity 분기 라우팅 어댑터.

LLMRouterPort (도메인) 의 1차 구현체. 두 종류 클라이언트 (외부/로컬) 를
주입받아 sensitivity 보고 정확히 한 쪽만 호출한다. 외부 호출 직전에 비용
가드(CallCounter) 를 통과시켜 일일 상한을 강제한다.

사용 예:
    router = LLMRouter(
        external=AnthropicClient(api_key=...),
        local=OllamaClient(host="localhost:11434"),
        external_counter=CallCounter(daily_limit=1000),
    )
    resp = await router.complete(request=LLMRequest(prompt="...", sensitivity="public"))
"""

from __future__ import annotations

from shared.domain.ports import LLMRequest, LLMResponse
from shared.infra_llm.client_ports import ExternalLLMClientPort, LocalLLMClientPort
from shared.infra_llm.counter import CallCounter


class LLMRouter:
    """sensitivity 보고 외부/로컬 LLM 으로 분기하는 어댑터.

    핵심 안전 정책: sensitivity=private 인 요청은 어떤 경우에도 외부 클라이언트
    에 도달하지 않는다. 라우터의 분기 코드 한 줄이 본 프로젝트 전반의 민감
    콘텐츠 보호 게이트라, 이 클래스는 의도적으로 작고 단순하게 유지된다 —
    분기 외의 책임(재시도, 폴백, 결과 파싱) 은 의도적으로 들이지 않는다.
    """

    def __init__(
        self,
        *,
        external: ExternalLLMClientPort,
        local: LocalLLMClientPort,
        external_counter: CallCounter | None = None,
    ) -> None:
        """두 종류 클라이언트와 선택적 비용 카운터를 받아 라우터를 구성한다.

        external_counter 가 None 이면 비용 가드는 비활성화된다 (테스트나
        학습 모드 용). 운영에서는 반드시 카운터를 주입한다.
        """
        self._external = external
        self._local = local
        self._external_counter = external_counter

    async def complete(self, *, request: LLMRequest) -> LLMResponse:
        """요청의 sensitivity 에 따라 적절한 클라이언트로 디스패치한다.

        - public  → external 클라이언트. 호출 직전에 카운터를 increment 하므로
                    상한 초과 시 외부 호출이 실제로 발생하지 않는다.
        - private → local 클라이언트. 외부 카운터에는 영향이 없다.

        응답의 llm_used 필드에 실제 사용된 모델 식별자를 박아 시연/로그에서
        라우팅 결과가 한눈에 보이게 한다.
        """
        if request.sensitivity == "private":
            text = await self._local.complete(
                prompt=request.prompt, max_tokens=request.max_tokens
            )
            return LLMResponse(text=text, llm_used=self._local.model_name)

        # public — 외부 호출 직전에 비용 가드 확인
        if self._external_counter is not None:
            self._external_counter.increment()
        text = await self._external.complete(
            prompt=request.prompt, max_tokens=request.max_tokens
        )
        return LLMResponse(text=text, llm_used=self._external.model_name)
