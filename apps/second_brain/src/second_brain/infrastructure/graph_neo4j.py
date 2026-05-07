"""Neo4jKnowledgeGraphAdapter — KnowledgeGraphPort 의 Neo4j 1차 구현.

bolt 프로토콜 + Cypher. 모든 Cypher 는 shared.infra_neo4j.queries 의 상수에서
가져오며, 어댑터 안에서 인라인으로 만들지 않는다 — TRD §9 grep 게이트로 강제.

엣지 라벨은 항상 RELATION 으로 통일하고 edge_type 은 속성에 저장한다 (queries.py
주석 참조). 이는 Cypher 동적 라벨 생성을 피하면서 typed edge 의미를 보존하는
패턴이다.

driver 는 외부 lifespan 에서 만들어 주입받는다 — 어댑터는 close 책임이 없다.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from neo4j import AsyncDriver

from second_brain.domain.entities import KnowledgeEdge, KnowledgeNode
from shared.domain.values import EdgeType, NodeId
from shared.infra_neo4j import queries


class Neo4jKnowledgeGraphAdapter:
    """KnowledgeGraphPort 의 Neo4j 구현.

    upsert 의미는 모두 Cypher MERGE 로 표현된다. 노드/엣지가 이미 존재하면
    새로 만들지 않고 속성만 갱신한다.
    """

    def __init__(self, *, driver: AsyncDriver, database: str) -> None:
        """driver 와 대상 database 명을 받는다 (보통 'neo4j')."""
        self._driver = driver
        self._database = database

    async def upsert_node(self, *, node: KnowledgeNode) -> NodeId:
        """노드 한 건을 MERGE 로 upsert 하고 id 를 돌려준다."""
        async with self._driver.session(database=self._database) as session:
            result = await session.run(
                queries.UPSERT_NODE,
                id=str(node.id),
                title=node.title,
                summary=node.summary,
                topic=node.topic,
                tags=list(node.tags),
                sensitivity=node.sensitivity,
                embedding_ref=node.embedding_ref,
                source_id=node.source_id,
                created_at=node.created_at.isoformat(),
            )
            record = await result.single()
            return NodeId(str(record["node_id"]))

    async def upsert_edge(self, *, edge: KnowledgeEdge) -> None:
        """엣지를 MERGE 로 upsert 한다.

        같은 (src, dst, edge_type) 조합이면 weight 만 갱신. 추가 속성이
        필요해지면 queries.UPSERT_EDGE 에 평탄한 (primitive) 속성을 추가하고
        여기서 그 키도 함께 넘겨준다 — Neo4j 는 dict/Map 을 속성으로 받지 않는다.
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                queries.UPSERT_EDGE,
                src=str(edge.from_node_id),
                dst=str(edge.to_node_id),
                edge_type=edge.edge_type.value,
                weight=edge.weight,
                created_at=edge.created_at.isoformat(),
            )

    async def get_node(self, *, node_id: NodeId) -> KnowledgeNode | None:
        """노드 한 건 조회. 없으면 None.

        Neo4j 노드 속성을 도메인 KnowledgeNode 로 다시 매핑한다 — created_at
        은 ISO 문자열로 저장됐으므로 datetime 으로 파싱한다.
        """
        async with self._driver.session(database=self._database) as session:
            result = await session.run(queries.GET_NODE, id=str(node_id))
            record = await result.single()
            if record is None:
                return None

            n = record["n"]
            props = dict(n)
            return _노드_매핑(props)

    async def get_neighbors(
        self,
        *,
        node_id: NodeId,
        edge_type: EdgeType | None,
        limit: int,
    ) -> list[KnowledgeNode]:
        """가중치 내림차순 이웃 노드 목록.

        edge_type 이 None 이면 모든 타입을 본다. 특정 타입만 보려면 enum 값을
        넘긴다.
        """
        async with self._driver.session(database=self._database) as session:
            result = await session.run(
                queries.GET_NEIGHBORS,
                id=str(node_id),
                edge_type=edge_type.value if edge_type is not None else None,
                limit=limit,
            )
            records = [r async for r in result]

        nodes: list[KnowledgeNode] = []
        for r in records:
            props = dict(r["neighbor"])
            nodes.append(_노드_매핑(props))
        return nodes


def _노드_매핑(props: dict[str, Any]) -> KnowledgeNode:
    """Neo4j 노드 속성 dict 를 도메인 KnowledgeNode 로 변환한다.

    created_at 이 ISO 문자열이거나 Neo4j DateTime 객체일 수 있어 둘 다 처리.
    """
    created_at = props.get("created_at")
    if isinstance(created_at, str):
        created_dt = datetime.fromisoformat(created_at)
    elif hasattr(created_at, "to_native"):
        # Neo4j DateTime 의 경우 — 실제로는 Cypher 에서 문자열로 저장하므로 거의 미발생
        created_dt = created_at.to_native()  # type: ignore[union-attr]
    else:
        created_dt = datetime.now(timezone.utc)

    return KnowledgeNode(
        id=NodeId(str(props.get("id"))),
        title=str(props.get("title", "")),
        summary=str(props.get("summary", "")),
        topic=str(props.get("topic", "")),
        tags=tuple(props.get("tags", []) or []),
        sensitivity=props.get("sensitivity", "public"),  # type: ignore[arg-type]
        source_id=str(props.get("source_id", "")),
        created_at=created_dt,
        embedding_ref=props.get("embedding_ref"),
    )
