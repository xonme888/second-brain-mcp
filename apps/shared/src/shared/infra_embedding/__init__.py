"""infra_embedding — 임베딩 호출의 sensitivity 라우팅.

LLMRouter 와 같은 정책을 임베딩에 적용한다 — public 텍스트는 외부 임베딩
API(OpenAI 등) 로, private 텍스트는 로컬 모델(sentence-transformers 등) 로
분기한다. 본 단계에서는 가짜 임베더만 제공하며 실제 어댑터는 후속 단계에서
같은 인터페이스로 추가한다.
"""

from shared.infra_embedding.embedder_ports import (
    ExternalEmbedderPort,
    LocalEmbedderPort,
)
from shared.infra_embedding.fakes import FakeExternalEmbedder, FakeLocalEmbedder
from shared.infra_embedding.ollama_embedder import OllamaEmbedder
from shared.infra_embedding.openai_embedder import OpenAIEmbedder
from shared.infra_embedding.router import EmbeddingRouter
from shared.infra_embedding.settings import OpenAIEmbeddingSettings

__all__ = [
    "ExternalEmbedderPort",
    "LocalEmbedderPort",
    "FakeExternalEmbedder",
    "FakeLocalEmbedder",
    "OllamaEmbedder",
    "OpenAIEmbedder",
    "OpenAIEmbeddingSettings",
    "EmbeddingRouter",
]
