"""실제 LLM 클라이언트들의 환경변수 설정.

각 백엔드별로 독립된 Settings 클래스를 둔다 — 부분 설정(Anthropic 만 있고
Ollama 없음 등) 도 자연스럽게 표현 가능하다.
"""

from __future__ import annotations

from shared.settings import BaseAppSettings


class AnthropicSettings(BaseAppSettings):
    """Anthropic Claude API 호출 설정.

    daily_limit 은 CallCounter 가 강제하는 일일 외부 호출 상한이다.
    """

    api_key: str
    model: str = "claude-haiku-4-5-20251001"
    daily_limit: int = 1000

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_ANTHROPIC_")


class OllamaSettings(BaseAppSettings):
    """로컬 Ollama 서버 연결 설정.

    base_url 은 docker-compose 의 ollama 서비스 또는 호스트 직접 설치 환경
    어느 쪽이든 가능. 모델은 LLM 용과 임베딩 용을 분리한다.
    """

    base_url: str = "http://localhost:11434"
    llm_model: str = "llama3.2:3b"
    embed_model: str = "mxbai-embed-large"

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_OLLAMA_")


class OpenAILLMSettings(BaseAppSettings):
    """OpenAI Chat Completions 호출 설정.

    SECONDBRAIN_OPENAI_ 접두사를 OpenAIEmbeddingSettings 와 공유한다.
    pydantic-settings 가 같은 접두사라도 각 클래스에 정의된 필드만 가져가므로
    두 클래스가 같은 .env 파일에서 독립적으로 로딩된다 (extra='ignore' 정책).

    daily_limit 은 외부 호출 비용 가드. CallCounter 에 주입된다.
    """

    api_key: str
    llm_model: str = "gpt-4o-mini"
    daily_limit: int = 1000

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_OPENAI_")
