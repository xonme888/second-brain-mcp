"""테스트 더블 — 결정적이고 호출 횟수를 셀 수 있는 가짜 LLM 클라이언트들.

본 단계에서는 실제 Anthropic / Ollama 클라이언트 어댑터 대신 이 가짜들로
LLMRouter 의 라우팅 로직과 안전 게이트를 검증한다. 가짜는 prompt 를 그대로
응답에 포함시켜 라우팅 경로를 단언하기 쉽게 한다.

call_count 를 외부에서 읽을 수 있어 테스트가 "외부 호출 0건" 같은 안전
정책을 직접 단언할 수 있다.
"""

from __future__ import annotations


class FakeExternalLLMClient:
    """ExternalLLMClientPort 를 만족하는 결정적 가짜 외부 클라이언트."""

    def __init__(self, *, model_name: str = "fake-external") -> None:
        """모델 식별자만 받는다 — 네트워크 자원이 없으니 즉시 사용 가능."""
        self._model_name = model_name
        self.call_count = 0

    @property
    def model_name(self) -> str:
        """식별자를 그대로 돌려준다."""
        return self._model_name

    async def complete(self, *, prompt: str, max_tokens: int) -> str:
        """호출 카운트를 1 늘리고 prompt 를 에코한 결과를 돌려준다."""
        self.call_count += 1
        return f"[외부 LLM 응답] {prompt[: max_tokens]}"


class FakeLocalLLMClient:
    """LocalLLMClientPort 를 만족하는 결정적 가짜 로컬 클라이언트."""

    def __init__(self, *, model_name: str = "fake-local") -> None:
        self._model_name = model_name
        self.call_count = 0

    @property
    def model_name(self) -> str:
        return self._model_name

    async def complete(self, *, prompt: str, max_tokens: int) -> str:
        """호출 카운트를 1 늘리고 prompt 를 에코한 결과를 돌려준다."""
        self.call_count += 1
        return f"[로컬 LLM 응답] {prompt[: max_tokens]}"
