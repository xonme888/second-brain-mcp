"""실제 임베딩 어댑터들의 환경변수 설정.

OpenAI 는 임베딩만 사용한다. 다른 OpenAI 기능은 본 프로젝트가 사용하지 않으므로
키 이름을 OPENAI_ 가 아닌 OPENAI_EMBED_ 같은 식으로 좁힐 수도 있지만,
사용자에게 익숙한 OPENAI_API_KEY 컨벤션을 따라 SECONDBRAIN_OPENAI_API_KEY 로 둔다.

Ollama 임베딩 모델 설정은 OllamaSettings (infra_llm.settings) 에 함께 들어 있다 —
같은 Ollama 서비스가 LLM 과 임베딩을 모두 제공하므로 분리할 이유가 없다.
"""

from __future__ import annotations

from shared.settings import BaseAppSettings


class OpenAIEmbeddingSettings(BaseAppSettings):
    """OpenAI 임베딩 API 설정.

    api_key 와 모델명만 받는다. 차원은 모델에 의해 결정된다 (text-embedding-
    3-small=1536).
    """

    api_key: str
    embed_model: str = "text-embedding-3-small"

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_OPENAI_")
