"""ChromaVectorStore 의 통합 테스트 — 실제 chromadb 라이브러리를 in-process 로 사용.

InMemoryVectorStore 와 같은 계약을 만족하는지 확인하고, 영속/조회/sensitivity
컬렉션 분리가 정상 동작하는지 단언한다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from shared.domain.ports import VectorRecord, VectorStorePort
from shared.domain.values import NodeId, Vector
from shared.infra_vector import ChromaVectorStore


def _벡터(*values: float) -> Vector:
    return Vector(values=values)


@pytest.fixture
def store(tmp_path: Path) -> ChromaVectorStore:
    """매 테스트마다 격리된 영속 디렉토리에 새 ChromaVectorStore."""
    return ChromaVectorStore(persist_directory=tmp_path)


class Test_Port_만족:
    def test_isinstance(self, store: ChromaVectorStore) -> None:
        assert isinstance(store, VectorStorePort)


class Test_저장_검색_사이클:
    """add → search 한 사이클이 정상 동작."""

    async def test_단일_레코드_조회(self, store: ChromaVectorStore) -> None:
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n1"),
                vector=_벡터(1.0, 0.0, 0.0),
                sensitivity="public",
                metadata={"snippet": "테스트"},
            )
        )

        matches = await store.search(vector=_벡터(1.0, 0.0, 0.0), top_k=5)

        assert len(matches) == 1
        assert matches[0].node_id == NodeId("n1")
        # 같은 벡터는 코사인 유사도 1.0 (Chroma distance 0)
        assert matches[0].score == pytest.approx(1.0, abs=0.001)
        assert matches[0].snippet == "테스트"

    async def test_여러_레코드_점수_내림차순(
        self, store: ChromaVectorStore
    ) -> None:
        await store.add(
            record=VectorRecord(
                node_id=NodeId("near"),
                vector=_벡터(1.0, 0.05),
                sensitivity="public",
                metadata={"snippet": "유사"},
            )
        )
        await store.add(
            record=VectorRecord(
                node_id=NodeId("far"),
                vector=_벡터(0.0, 1.0),
                sensitivity="public",
                metadata={"snippet": "다른"},
            )
        )

        matches = await store.search(vector=_벡터(1.0, 0.0), top_k=2)

        assert len(matches) == 2
        assert matches[0].node_id == NodeId("near")
        assert matches[0].score > matches[1].score


class Test_sensitivity_컬렉션_분리:
    async def test_public_검색은_private_레코드_안보임(
        self, store: ChromaVectorStore
    ) -> None:
        await store.add(
            record=VectorRecord(
                node_id=NodeId("pub"),
                vector=_벡터(1.0, 0.0),
                sensitivity="public",
                metadata={},
            )
        )
        await store.add(
            record=VectorRecord(
                node_id=NodeId("priv"),
                vector=_벡터(1.0, 0.0),
                sensitivity="private",
                metadata={},
            )
        )

        matches = await store.search(vector=_벡터(1.0, 0.0), top_k=10)
        ids = {m.node_id for m in matches}
        assert NodeId("pub") in ids
        assert NodeId("priv") not in ids

    async def test_명시적_private_scope(self, store: ChromaVectorStore) -> None:
        await store.add(
            record=VectorRecord(
                node_id=NodeId("pub"),
                vector=_벡터(1.0, 0.0),
                sensitivity="public",
                metadata={},
            )
        )
        await store.add(
            record=VectorRecord(
                node_id=NodeId("priv"),
                vector=_벡터(1.0, 0.0),
                sensitivity="private",
                metadata={},
            )
        )

        matches = await store.search_in_scope(
            vector=_벡터(1.0, 0.0), top_k=10, sensitivity="private"
        )
        ids = {m.node_id for m in matches}
        assert NodeId("priv") in ids
        assert NodeId("pub") not in ids


class Test_업서트:
    async def test_같은_id_재저장은_갱신(self, store: ChromaVectorStore) -> None:
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n1"),
                vector=_벡터(1.0, 0.0),
                sensitivity="public",
                metadata={"snippet": "v1"},
            )
        )
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n1"),
                vector=_벡터(0.0, 1.0),
                sensitivity="public",
                metadata={"snippet": "v2"},
            )
        )

        # 카운트는 1 유지
        assert store.count("public") == 1
        # 갱신된 벡터 방향으로 검색하면 점수 1.0
        matches = await store.search(vector=_벡터(0.0, 1.0), top_k=1)
        assert matches[0].score == pytest.approx(1.0, abs=0.001)
        assert matches[0].snippet == "v2"


class Test_영속:
    """persist_directory 가 같으면 다른 인스턴스에서도 데이터를 본다."""

    async def test_재open으로_같은_데이터(self, tmp_path: Path) -> None:
        # Given — 첫 인스턴스로 add
        store1 = ChromaVectorStore(persist_directory=tmp_path)
        await store1.add(
            record=VectorRecord(
                node_id=NodeId("persisted"),
                vector=_벡터(0.7, 0.7),
                sensitivity="public",
                metadata={"snippet": "남아있어야 함"},
            )
        )

        # When — 새 인스턴스로 같은 디렉토리 열기
        store2 = ChromaVectorStore(persist_directory=tmp_path)

        # Then — 이전 데이터가 보임
        matches = await store2.search(vector=_벡터(0.7, 0.7), top_k=1)
        assert len(matches) == 1
        assert matches[0].node_id == NodeId("persisted")
