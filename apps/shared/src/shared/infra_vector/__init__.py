"""infra_vector — 벡터 저장과 유사도 검색 어댑터.

본 단계에서는 InMemoryVectorStore (결정적 인메모리 구현) 만 제공한다. Chroma
어댑터는 후속 단계에서 같은 VectorStorePort 를 만족시켜 추가한다 — 도메인은
어떤 백엔드인지 모른다.
"""

from shared.infra_vector.memory_store import InMemoryVectorStore

__all__ = ["InMemoryVectorStore"]


def __getattr__(name: str):
    """ChromaVectorStore 는 lazy import — chromadb 가 무거운 의존성이라 사용 시점에만."""
    if name == "ChromaVectorStore":
        from shared.infra_vector.chroma_store import ChromaVectorStore

        return ChromaVectorStore
    raise AttributeError(f"module 'shared.infra_vector' has no attribute {name!r}")
