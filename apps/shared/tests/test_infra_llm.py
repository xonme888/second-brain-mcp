"""LLMRouter 의 sensitivity 분기, 비용 가드(CallCounter) 의 동작 계약을 검증한다.

sensitivity=public → External 클라이언트, sensitivity=private → Local 클라이언트
로 분기되는 핵심 정책이 정확히 적용되는지를 단언한다. 외부 클라이언트가 private
요청을 받지 않는지, 로컬이 public 요청을 받지 않는지를 호출 카운터로 확인해
"외부 호출 0건" 같은 안전 게이트를 테스트 단계에서 검증할 수 있게 한다.
"""

from __future__ import annotations

import pytest

from shared.domain.ports import LLMRequest, LLMRouterPort
from shared.infra_llm import (
    CallCounter,
    DailyCallLimitExceeded,
    FakeExternalLLMClient,
    FakeLocalLLMClient,
    LLMRouter,
)


@pytest.fixture
def 라우터_세팅() -> tuple[LLMRouter, FakeExternalLLMClient, FakeLocalLLMClient]:
    """매 테스트마다 새 가짜 클라이언트와 라우터를 만들어 돌려준다.

    이 셋업은 호출 카운트가 다른 테스트의 영향을 받지 않게 격리한다.
    """
    external = FakeExternalLLMClient(model_name="fake-anthropic-haiku")
    local = FakeLocalLLMClient(model_name="fake-ollama-llama3.2")
    router = LLMRouter(external=external, local=local)
    return router, external, local


class Test_sensitivity_분기:
    """sensitivity 값에 따라 외부/로컬 클라이언트 중 하나만 호출된다."""

    async def test_public_요청은_외부_클라이언트만_호출한다(
        self,
        라우터_세팅: tuple[LLMRouter, FakeExternalLLMClient, FakeLocalLLMClient],
    ) -> None:
        # Given
        router, external, local = 라우터_세팅
        req = LLMRequest(prompt="공개 질문", sensitivity="public")

        # When
        resp = await router.complete(request=req)

        # Then — 외부 호출 1, 로컬 호출 0
        assert external.call_count == 1
        assert local.call_count == 0
        assert resp.llm_used == "fake-anthropic-haiku"

    async def test_private_요청은_로컬_클라이언트만_호출한다(
        self,
        라우터_세팅: tuple[LLMRouter, FakeExternalLLMClient, FakeLocalLLMClient],
    ) -> None:
        # Given
        router, external, local = 라우터_세팅
        req = LLMRequest(prompt="비공개 질문", sensitivity="private")

        # When
        resp = await router.complete(request=req)

        # Then — 로컬 호출 1, **외부 호출 0** (안전 정책의 핵심)
        assert local.call_count == 1
        assert external.call_count == 0
        assert resp.llm_used == "fake-ollama-llama3.2"

    async def test_여러_요청을_섞어도_각자_올바른_백엔드로_간다(
        self,
        라우터_세팅: tuple[LLMRouter, FakeExternalLLMClient, FakeLocalLLMClient],
    ) -> None:
        # Given
        router, external, local = 라우터_세팅

        # When — public 2회, private 3회 섞어 호출
        await router.complete(request=LLMRequest(prompt="P1", sensitivity="public"))
        await router.complete(request=LLMRequest(prompt="S1", sensitivity="private"))
        await router.complete(request=LLMRequest(prompt="P2", sensitivity="public"))
        await router.complete(request=LLMRequest(prompt="S2", sensitivity="private"))
        await router.complete(request=LLMRequest(prompt="S3", sensitivity="private"))

        # Then
        assert external.call_count == 2
        assert local.call_count == 3


class Test_LLMRouter_Port_만족:
    """LLMRouter 구현체가 LLMRouterPort Protocol 을 만족한다."""

    def test_runtime_isinstance_검증(
        self,
        라우터_세팅: tuple[LLMRouter, FakeExternalLLMClient, FakeLocalLLMClient],
    ) -> None:
        router, _, _ = 라우터_세팅
        assert isinstance(router, LLMRouterPort)


class Test_CallCounter_비용_가드:
    """일일 호출 상한을 넘으면 즉시 예외로 실패한다."""

    async def test_상한_안에서는_정상_호출(self) -> None:
        # Given — 상한 3 의 카운터로 감싼 외부 클라이언트
        external = FakeExternalLLMClient(model_name="fake-ext")
        local = FakeLocalLLMClient(model_name="fake-local")
        counter = CallCounter(daily_limit=3)
        router = LLMRouter(external=external, local=local, external_counter=counter)

        # When — 3회까지는 통과
        for i in range(3):
            await router.complete(
                request=LLMRequest(prompt=f"q{i}", sensitivity="public")
            )

        # Then
        assert counter.used_today == 3

    async def test_상한_초과시_즉시_예외(self) -> None:
        # Given — 상한 2
        external = FakeExternalLLMClient(model_name="fake-ext")
        local = FakeLocalLLMClient(model_name="fake-local")
        counter = CallCounter(daily_limit=2)
        router = LLMRouter(external=external, local=local, external_counter=counter)

        # 2회는 정상
        await router.complete(request=LLMRequest(prompt="q1", sensitivity="public"))
        await router.complete(request=LLMRequest(prompt="q2", sensitivity="public"))

        # When / Then — 3회째가 차단됨
        with pytest.raises(DailyCallLimitExceeded):
            await router.complete(request=LLMRequest(prompt="q3", sensitivity="public"))

    async def test_로컬_호출은_외부_카운터에_영향_없다(self) -> None:
        # Given — 외부 상한 1
        external = FakeExternalLLMClient(model_name="fake-ext")
        local = FakeLocalLLMClient(model_name="fake-local")
        counter = CallCounter(daily_limit=1)
        router = LLMRouter(external=external, local=local, external_counter=counter)

        # When — 로컬만 여러 번
        for i in range(5):
            await router.complete(
                request=LLMRequest(prompt=f"s{i}", sensitivity="private")
            )

        # Then — 외부 카운터 0 유지
        assert counter.used_today == 0
