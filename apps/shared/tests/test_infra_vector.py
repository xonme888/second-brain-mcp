"""InMemoryVectorStore 의 sensitivity 별 컬렉션 분리와 코사인 유사도 검색 동작.

이 인메모리 구현은 통합 테스트용이며 결정적이다. 운영에서는 같은
VectorStorePort 를 만족하는 Chroma 어댑터로 교체된다.
"""

from __future__ import annotations

import pytest

from shared.domain.ports import VectorRecord, VectorStorePort
from shared.domain.values import NodeId, Vector
from shared.infra_vector import InMemoryVectorStore


def _벡터(*values: float) -> Vector:
    """짧게 벡터를 만드는 헬퍼."""
    return Vector(values=values)


class Test_Port_만족:
    def test_isinstance_검증(self) -> None:
        store = InMemoryVectorStore()
        assert isinstance(store, VectorStorePort)


class Test_저장_조회_기본:
    """add 한 레코드를 search 로 점수 내림차순으로 되찾는다."""

    async def test_가장_가까운_벡터가_점수_1에_가까이_나온다(self) -> None:
        # Given — 동일 벡터를 저장
        store = InMemoryVectorStore()
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n1"),
                vector=_벡터(1.0, 0.0, 0.0),
                sensitivity="public",
                metadata={"snippet": "동일"},
            )
        )

        # When — 같은 방향 벡터로 검색
        matches = await store.search(vector=_벡터(1.0, 0.0, 0.0), top_k=1)

        # Then
        assert len(matches) == 1
        assert matches[0].node_id == NodeId("n1")
        assert matches[0].score == pytest.approx(1.0)

    async def test_여러_레코드_점수_내림차순_정렬(self) -> None:
        # Given
        store = InMemoryVectorStore()
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n_far"),
                vector=_벡터(0.0, 1.0),
                sensitivity="public",
                metadata={"snippet": "다른 방향"},
            )
        )
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n_near"),
                vector=_벡터(1.0, 0.05),
                sensitivity="public",
                metadata={"snippet": "유사"},
            )
        )

        # When — n_near 가 더 가까운 방향
        matches = await store.search(vector=_벡터(1.0, 0.0), top_k=2)

        # Then
        assert [m.node_id for m in matches] == [NodeId("n_near"), NodeId("n_far")]
        assert matches[0].score > matches[1].score


class Test_sensitivity_컬렉션_분리:
    """sensitivity 다른 레코드는 기본 검색에서 cross-leak 되지 않는다."""

    async def test_public_검색은_private_레코드를_보지_않는다(self) -> None:
        # Given — 같은 벡터를 두 sensitivity 로 저장
        store = InMemoryVectorStore()
        await store.add(
            record=VectorRecord(
                node_id=NodeId("pub"),
                vector=_벡터(1.0, 0.0),
                sensitivity="public",
                metadata={"snippet": "공개"},
            )
        )
        await store.add(
            record=VectorRecord(
                node_id=NodeId("priv"),
                vector=_벡터(1.0, 0.0),
                sensitivity="private",
                metadata={"snippet": "비공개"},
            )
        )

        # When — sensitivity_scope 미지정 시 기본 public
        matches = await store.search(vector=_벡터(1.0, 0.0), top_k=10)

        # Then — public 만 보임
        ids = [m.node_id for m in matches]
        assert NodeId("pub") in ids
        assert NodeId("priv") not in ids

    async def test_명시적_private_scope로_검색하면_private만_보인다(self) -> None:
        # Given
        store = InMemoryVectorStore()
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

        # When — 명시적으로 private scope
        matches = await store.search_in_scope(
            vector=_벡터(1.0, 0.0), top_k=10, sensitivity="private"
        )

        # Then
        ids = [m.node_id for m in matches]
        assert NodeId("priv") in ids
        assert NodeId("pub") not in ids


class Test_차원_불일치_검증:
    """검색 벡터의 차원이 저장된 벡터와 다르면 즉시 실패한다."""

    async def test_차원_다른_검색_벡터는_명확한_에러(self) -> None:
        # Given
        store = InMemoryVectorStore()
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n"),
                vector=_벡터(1.0, 0.0, 0.0),
                sensitivity="public",
                metadata={},
            )
        )

        # When / Then — 2차원 벡터로 검색하면 ValueError
        with pytest.raises(ValueError):
            await store.search(vector=_벡터(1.0, 0.0), top_k=1)


class Test_업서트:
    """같은 node_id 로 add 하면 새로 추가하지 않고 기존 레코드를 갱신한다."""

    async def test_같은_id_재저장은_업서트(self) -> None:
        # Given
        store = InMemoryVectorStore()
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n1"),
                vector=_벡터(1.0, 0.0),
                sensitivity="public",
                metadata={"v": 1},
            )
        )
        # When — 같은 id 로 다른 벡터 저장
        await store.add(
            record=VectorRecord(
                node_id=NodeId("n1"),
                vector=_벡터(0.0, 1.0),
                sensitivity="public",
                metadata={"v": 2},
            )
        )

        # Then — 카운트 1 유지, 마지막 값으로 갱신
        assert store.count("public") == 1
        matches = await store.search(vector=_벡터(0.0, 1.0), top_k=1)
        assert matches[0].score == pytest.approx(1.0)
