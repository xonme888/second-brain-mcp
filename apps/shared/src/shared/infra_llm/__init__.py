"""infra_llm — LLM 호출의 sensitivity 라우팅과 비용 가드.

본 프로젝트의 모든 LLM 호출은 이 패키지의 LLMRouter 를 거친다. 라우터는
요청의 sensitivity 를 보고 외부 LLM (Anthropic Claude) 과 로컬 LLM (Ollama)
중 하나로만 디스패치한다 — private 콘텐츠가 외부로 나가지 않게 막는 핵심
안전 게이트가 여기 산다.

CallCounter 는 일일 외부 호출 상한을 강제해 비용 폭주를 막는다.

본 단계에서는 Fake 클라이언트만 제공한다. 실제 Anthropic / Ollama 클라이언트
어댑터는 후속 단계에서 같은 ExternalLLMClientPort / LocalLLMClientPort
인터페이스를 만족시켜 추가한다.
"""

from shared.infra_llm.anthropic_client import AnthropicLLMClient
from shared.infra_llm.client_ports import ExternalLLMClientPort, LocalLLMClientPort
from shared.infra_llm.counter import CallCounter, DailyCallLimitExceeded
from shared.infra_llm.fakes import FakeExternalLLMClient, FakeLocalLLMClient
from shared.infra_llm.ollama_client import OllamaLLMClient
from shared.infra_llm.openai_client import OpenAILLMClient
from shared.infra_llm.router import LLMRouter
from shared.infra_llm.settings import (
    AnthropicSettings,
    OllamaSettings,
    OpenAILLMSettings,
)

__all__ = [
    "AnthropicLLMClient",
    "AnthropicSettings",
    "ExternalLLMClientPort",
    "LocalLLMClientPort",
    "CallCounter",
    "DailyCallLimitExceeded",
    "FakeExternalLLMClient",
    "FakeLocalLLMClient",
    "OllamaLLMClient",
    "OllamaSettings",
    "OpenAILLMClient",
    "OpenAILLMSettings",
    "LLMRouter",
]
