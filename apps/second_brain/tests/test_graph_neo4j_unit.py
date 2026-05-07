"""Neo4jKnowledgeGraphAdapter 의 단위 테스트 — driver 와 session 을 mock 으로 검증.

진짜 Neo4j 연결 없이 Cypher 호출 인자와 응답 파싱이 올바른지 단언한다. 실제
Neo4j 통합 테스트는 docker-compose up 후 별도 마커로 실행 가능 (선택).
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from second_brain.domain.entities import KnowledgeEdge, KnowledgeNode
from second_brain.domain.ports import KnowledgeGraphPort
from second_brain.infrastructure.graph_neo4j import Neo4jKnowledgeGraphAdapter
from shared.domain.values import EdgeId, EdgeType, NodeId


def _이제() -> datetime:
    return datetime(2026, 5, 8, 10, 0, 0, tzinfo=timezone.utc)


def _노드(id_str: str = "n-1") -> KnowledgeNode:
    return KnowledgeNode(
        id=NodeId(id_str),
        title="테스트 노드",
        summary="요약",
        topic="심리학",
        tags=("t1", "t2"),
        sensitivity="public",
        source_id="src-1",
        created_at=_이제(),
        embedding_ref=None,
    )


def _세션_컨텍스트_mock(*, single_value: dict | None = None, async_iter: list | None = None) -> MagicMock:
    """async with driver.session() 패턴을 흉내내는 mock 을 만든다.

    single_value 가 주어지면 result.single() 가 그 dict 를 반환한다.
    async_iter 가 주어지면 result 를 async for 로 순회 가능하게 한다.
    """
    result = MagicMock()
    result.single = AsyncMock(return_value=single_value)

    if async_iter is not None:

        async def _aiter(self):  # type: ignore[no-untyped-def]
            for item in async_iter:
                yield item

        result.__aiter__ = _aiter

    session = MagicMock()
    session.run = AsyncMock(return_value=result)
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=None)

    driver = MagicMock()
    driver.session = MagicMock(return_value=session)
    return driver, session, result


class Test_Port_만족:
    def test_isinstance(self) -> None:
        driver, _, _ = _세션_컨텍스트_mock()
        adapter = Neo4jKnowledgeGraphAdapter(driver=driver, database="neo4j")
        assert isinstance(adapter, KnowledgeGraphPort)


class Test_upsert_node:
    """노드 upsert 가 올바른 Cypher 와 파라미터로 호출되는지."""

    async def test_파라미터_바인딩(self) -> None:
        driver, session, _ = _세션_컨텍스트_mock(
            single_value={"node_id": "n-1"}
        )
        adapter = Neo4jKnowledgeGraphAdapter(driver=driver, database="neo4j")

        await adapter.upsert_node(node=_노드())

        # Cypher 호출 인자 검증
        call_args = session.run.call_args
        assert call_args is not None
        cypher = call_args.args[0]
        params = call_args.kwargs
        assert "MERGE" in cypher
        assert params["id"] == "n-1"
        assert params["sensitivity"] == "public"
        assert params["tags"] == ["t1", "t2"]


class Test_upsert_edge:
    async def test_typed_edge_파라미터(self) -> None:
        driver, session, _ = _세션_컨텍스트_mock()
        adapter = Neo4jKnowledgeGraphAdapter(driver=driver, database="neo4j")

        edge = KnowledgeEdge(
            id=EdgeId("e-1"),
            from_node_id=NodeId("n-1"),
            to_node_id=NodeId("n-2"),
            edge_type=EdgeType.EXTENDS,
            weight=0.82,
            created_at=_이제(),
        )

        await adapter.upsert_edge(edge=edge)

        call_args = session.run.call_args
        params = call_args.kwargs
        assert params["src"] == "n-1"
        assert params["dst"] == "n-2"
        assert params["edge_type"] == "EXTENDS"
        assert params["weight"] == 0.82


class Test_get_node:
    async def test_없으면_None(self) -> None:
        driver, _, _ = _세션_컨텍스트_mock(single_value=None)
        adapter = Neo4jKnowledgeGraphAdapter(driver=driver, database="neo4j")

        result = await adapter.get_node(node_id=NodeId("없음"))
        assert result is None

    async def test_있으면_도메인_엔티티로_매핑(self) -> None:
        # Neo4j 노드 속성 dict (Record["n"] 가 dict 처럼 동작)
        node_props = {
            "id": "n-1",
            "title": "확증편향",
            "summary": "요약 본문",
            "topic": "심리학",
            "tags": ["심리학", "인지편향"],
            "sensitivity": "public",
            "source_id": "src-1",
            "created_at": "2026-05-08T10:00:00+00:00",
            "embedding_ref": "vec-1",
        }
        driver, _, _ = _세션_컨텍스트_mock(single_value={"n": node_props})
        adapter = Neo4jKnowledgeGraphAdapter(driver=driver, database="neo4j")

        node = await adapter.get_node(node_id=NodeId("n-1"))
        assert node is not None
        assert node.title == "확증편향"
        assert node.tags == ("심리학", "인지편향")
        assert node.sensitivity == "public"


class Test_get_neighbors:
    async def test_빈_결과(self) -> None:
        driver, _, _ = _세션_컨텍스트_mock(async_iter=[])
        adapter = Neo4jKnowledgeGraphAdapter(driver=driver, database="neo4j")

        neighbors = await adapter.get_neighbors(
            node_id=NodeId("n-1"), edge_type=None, limit=10
        )
        assert neighbors == []

    async def test_여러_이웃_매핑(self) -> None:
        # async iter 로 두 record 반환
        records = [
            {
                "neighbor": {
                    "id": "n-2",
                    "title": "메타인지",
                    "summary": "s",
                    "topic": "심리학",
                    "tags": ["메타"],
                    "sensitivity": "public",
                    "source_id": "src-2",
                    "created_at": "2026-05-08T10:00:00+00:00",
                },
                "edge_type": "RELATED",
                "weight": 0.7,
            }
        ]
        driver, _, _ = _세션_컨텍스트_mock(async_iter=records)
        adapter = Neo4jKnowledgeGraphAdapter(driver=driver, database="neo4j")

        neighbors = await adapter.get_neighbors(
            node_id=NodeId("n-1"), edge_type=EdgeType.RELATED, limit=5
        )
        assert len(neighbors) == 1
        assert neighbors[0].title == "메타인지"
