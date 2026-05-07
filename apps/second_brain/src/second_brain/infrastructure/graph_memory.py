"""InMemoryKnowledgeGraph — KnowledgeGraphPort 의 인메모리 구현.

본 단계의 1차 구현 / 통합 테스트용. 실제 Neo4jKnowledgeGraphAdapter (bolt +
Cypher) 는 후속 단계에서 같은 Port 를 만족시켜 추가된다.

upsert 의미: 같은 id 의 노드/엣지가 있으면 새로 만들지 않고 갱신.
"""

from __future__ import annotations

from second_brain.domain.entities import KnowledgeEdge, KnowledgeNode
from shared.domain.values import EdgeType, NodeId


class InMemoryKnowledgeGraph:
    """KnowledgeGraphPort 의 인메모리 구현.

    노드는 dict 로, 엣지는 (from, to, type) 튜플을 키로 하는 dict 로 보관한다.
    이웃 조회는 단순 순회 — 작은 데이터에 충분히 빠르고 결정적이다.
    """

    def __init__(self) -> None:
        self._nodes: dict[NodeId, KnowledgeNode] = {}
        self._edges: dict[tuple[NodeId, NodeId, EdgeType], KnowledgeEdge] = {}

    async def upsert_node(self, *, node: KnowledgeNode) -> NodeId:
        """노드를 dict 에 저장(또는 갱신) 하고 id 를 돌려준다."""
        self._nodes[node.id] = node
        return node.id

    async def upsert_edge(self, *, edge: KnowledgeEdge) -> None:
        """같은 (from, to, type) 조합이 있으면 갱신, 없으면 추가."""
        key = (edge.from_node_id, edge.to_node_id, edge.edge_type)
        self._edges[key] = edge

    async def get_node(self, *, node_id: NodeId) -> KnowledgeNode | None:
        return self._nodes.get(node_id)

    async def get_neighbors(
        self,
        *,
        node_id: NodeId,
        edge_type: EdgeType | None,
        limit: int,
    ) -> list[KnowledgeNode]:
        """노드의 이웃을 가중치 내림차순으로 돌려준다.

        엣지는 무방향으로 취급 — from/to 어느 쪽이 주어진 노드여도 이웃으로
        간주한다.
        """
        related: list[tuple[float, NodeId]] = []
        for (a, b, et), edge in self._edges.items():
            if edge_type is not None and et != edge_type:
                continue
            if a == node_id:
                related.append((edge.weight, b))
            elif b == node_id:
                related.append((edge.weight, a))

        related.sort(key=lambda pair: pair[0], reverse=True)
        result: list[KnowledgeNode] = []
        for _, neighbor_id in related[:limit]:
            n = self._nodes.get(neighbor_id)
            if n is not None:
                result.append(n)
        return result

    # --- 관찰용 (테스트/디버깅) ---

    def node_count(self) -> int:
        return len(self._nodes)

    def edge_count(self) -> int:
        return len(self._edges)
