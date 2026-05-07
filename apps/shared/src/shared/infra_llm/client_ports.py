"""LLMRouter 가 내부적으로 의존하는 두 종류 클라이언트 Port.

LLMRouter 는 sensitivity 를 보고 둘 중 하나를 부른다. 외부 클라이언트는
Anthropic 등 클라우드 LLM 호출을, 로컬 클라이언트는 Ollama 같은 호스트 내
LLM 호출을 책임진다. 둘 다 비동기, 같은 시그니처를 가지지만 의미적으로 분리해
타입 단계에서 잘못된 라우팅을 막는다.

이 Port 들은 LLMRouterPort (도메인) 와 다르다. 도메인 Port 는 "라우터" 라는
한 개념을 외부에 제공하고, 여기 두 Port 는 그 라우터의 내부 부품이다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class ExternalLLMClientPort(Protocol):
    """외부(클라우드) LLM 클라이언트 — Anthropic Claude 등.

    구현체는 네트워크 호출을 수행하며 실패 가능성, 비용, 지연이 있다. 본
    프로젝트에서는 sensitivity=public 요청만 이 클라이언트로 흘러야 한다.
    """

    @property
    def model_name(self) -> str:
        """현재 사용 중인 모델 식별자 (로그/응답 메타에 표시)."""
        ...

    async def complete(self, *, prompt: str, max_tokens: int) -> str:
        """프롬프트를 받아 응답 텍스트를 돌려준다."""
        ...


@runtime_checkable
class LocalLLMClientPort(Protocol):
    """로컬(호스트 내) LLM 클라이언트 — Ollama 등.

    구현체는 호스트에 설치된 모델을 부른다. 외부 네트워크가 필요 없으며,
    sensitivity=private 요청은 반드시 이 클라이언트로만 흘러야 한다.
    """

    @property
    def model_name(self) -> str:
        """현재 사용 중인 모델 식별자."""
        ...

    async def complete(self, *, prompt: str, max_tokens: int) -> str:
        """프롬프트를 받아 응답 텍스트를 돌려준다."""
        ...
