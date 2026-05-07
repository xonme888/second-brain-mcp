"""ChromaVectorStore — VectorStorePort 의 Chroma 1차 구현 (in-process).

본 단계에서 Chroma 는 별도 서버가 아니라 PersistentClient 로 in-process 로
사용한다 — 단일 디렉토리에 영속, 외부 서비스 의존 없음. 운영 규모가 커지면
같은 Port 를 만족하는 ChromaServerAdapter 로 교체 가능.

sensitivity 별로 별도 컬렉션을 분리해서 cross-leak 을 막는다 (InMemoryVectorStore
와 동일한 정책). 기본 search 는 public 컬렉션만 본다.
"""

from __future__ import annotations

import logging
from pathlib import Path

from shared.domain.ports import VectorMatch, VectorRecord
from shared.domain.values import NodeId, Sensitivity, Vector

# Chroma 의 자체 임베딩 함수는 사용하지 않는다 — 우리는 EmbeddingRouter 가 만든
# 벡터를 직접 add 한다. Chroma 가 OnnxRuntime 기본 임베더를 끌어들이는 것을 막기
# 위해 embedding_function=None 을 명시적으로 넘겨야 하는 버전이 있다.

# Chroma 의 기본 로깅이 너무 시끄러워서 한 번 줄여 둔다 (어댑터가 import 될 때).
logging.getLogger("chromadb").setLevel(logging.WARNING)


class ChromaVectorStore:
    """VectorStorePort 의 Chroma in-process 구현.

    sensitivity 별로 컬렉션을 분리하며, 컬렉션 이름은 'secondbrain_public' /
    'secondbrain_private' 로 고정된다.
    """

    def __init__(self, *, persist_directory: Path) -> None:
        """영속 디렉토리 경로를 받아 Chroma PersistentClient 를 만든다.

        디렉토리가 없으면 Chroma 가 자동으로 만든다. 같은 디렉토리를 다시 열면
        기존 데이터가 그대로 보존된다 — 프로세스 재시작 시 영속.
        """
        # chromadb import 는 클래스 안에서 lazy 하게 — 본 어댑터가 사용되지 않는
        # 환경(테스트의 일부) 에서 무거운 import 비용을 회피
        import chromadb

        self._client = chromadb.PersistentClient(path=str(persist_directory))

        # 두 컬렉션을 idempotent 하게 생성 (이미 있으면 그대로 사용)
        self._collections = {
            "public": self._client.get_or_create_collection(
                name="secondbrain_public",
                # 우리가 직접 벡터를 add 하므로 임베딩 함수는 필요 없다
                embedding_function=None,
                metadata={"hnsw:space": "cosine"},
            ),
            "private": self._client.get_or_create_collection(
                name="secondbrain_private",
                embedding_function=None,
                metadata={"hnsw:space": "cosine"},
            ),
        }

    def count(self, sensitivity: Sensitivity) -> int:
        """주어진 컬렉션의 레코드 수 (관찰용)."""
        return self._collections[sensitivity].count()

    async def add(self, *, record: VectorRecord) -> None:
        """레코드를 sensitivity 컬렉션에 upsert.

        Chroma 의 upsert 는 같은 id 를 다시 add 하면 자동으로 갱신한다.
        """
        coll = self._collections[record.sensitivity]
        coll.upsert(
            ids=[str(record.node_id)],
            embeddings=[list(record.vector.values)],
            metadatas=[{**record.metadata, "node_id": str(record.node_id)}],
        )

    async def search(self, *, vector: Vector, top_k: int) -> list[VectorMatch]:
        """기본 검색 — public 컬렉션 안에서만."""
        return await self.search_in_scope(
            vector=vector, top_k=top_k, sensitivity="public"
        )

    async def search_in_scope(
        self, *, vector: Vector, top_k: int, sensitivity: Sensitivity
    ) -> list[VectorMatch]:
        """주어진 sensitivity 컬렉션 안에서 코사인 유사도 top_k 검색.

        Chroma 의 distance 는 코사인 거리(0 가까울수록 유사) 라 score 로 변환한다:
        score = 1 - distance.
        """
        coll = self._collections[sensitivity]
        if coll.count() == 0:
            return []

        result = coll.query(
            query_embeddings=[list(vector.values)],
            n_results=min(top_k, coll.count()),
        )

        ids = result.get("ids", [[]])[0]
        distances = result.get("distances", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]

        matches: list[VectorMatch] = []
        for id_str, distance, meta in zip(ids, distances, metadatas):
            score = 1.0 - float(distance)
            snippet = ""
            if isinstance(meta, dict):
                snippet = str(meta.get("snippet", ""))
            matches.append(
                VectorMatch(node_id=NodeId(str(id_str)), score=score, snippet=snippet)
            )
        return matches
