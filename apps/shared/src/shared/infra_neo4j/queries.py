"""Cypher 쿼리 상수 모듈 — 모든 Cypher 는 여기서만 정의한다.

인라인 문자열로 Cypher 를 만드는 것은 본 프로젝트에서 금지된다 (TRD §9 grep
게이트로 검증). 이유:
- 한 곳에 모여 있어야 리뷰·튜닝·인덱스 정렬이 쉽다
- 도메인/Adapter 코드에서 Cypher 가 산발적으로 등장하면 스키마 변경 시
  추적하기 어렵다
- 동적 쿼리 생성은 SQL injection 류 위험을 들여오므로 의도적으로 금지한다 —
  파라미터는 항상 `params` 로 바인딩한다

여기 정의된 쿼리는 KnowledgeGraph 어댑터 구현 단계에서 실제로 실행된다. 본
단계에서는 상수 정의와 멱등 인덱스 패턴만 박아 두고, 실행은 후속 단계의
어댑터에서 다룬다.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# 노드/엣지 upsert
# ---------------------------------------------------------------------------

UPSERT_NODE = """
MERGE (n:KnowledgeNode {id: $id})
SET n.title = $title,
    n.summary = $summary,
    n.topic = $topic,
    n.tags = $tags,
    n.sensitivity = $sensitivity,
    n.embedding_ref = $embedding_ref,
    n.source_id = $source_id,
    n.created_at = coalesce(n.created_at, $created_at),
    n.updated_at = $created_at
RETURN n.id AS node_id
""".strip()
"""KnowledgeNode 를 id 기준으로 upsert 한다.

같은 id 가 이미 있으면 created_at 은 보존하고 나머지 메타만 갱신한다.
응답으로 노드 id 를 돌려주어 호출자가 후속 엣지 생성에 사용한다.
"""


UPSERT_EDGE = """
MATCH (src:KnowledgeNode {id: $src})
MATCH (dst:KnowledgeNode {id: $dst})
MERGE (src)-[r:RELATION {edge_type: $edge_type}]->(dst)
SET r.weight = $weight,
    r.created_at = coalesce(r.created_at, $created_at),
    r.updated_at = $created_at
RETURN elementId(r) AS edge_id
""".strip()
"""두 노드 사이에 typed edge 를 upsert 한다.

같은 (src, dst, edge_type) 조합이 있으면 새로 만들지 않고 가중치만 갱신한다.

엣지 라벨은 실제 라벨이 아닌 RELATION 으로 통일하고 edge_type 을 속성으로
저장한다. 이는 라벨 동적 생성을 피하면서 typed edge 의미를 보존하는 패턴.

추가 properties 가 필요해지면 평탄한 (primitive) 속성으로 풀어서 SET 에 추가
한다 — Neo4j 속성은 dict/Map 을 받지 않으므로 nested 객체는 별도 키로 풀어야
한다. elementId() 는 Neo4j 5.x 의 안정 식별자 (deprecated id() 대체).
"""


# ---------------------------------------------------------------------------
# 조회
# ---------------------------------------------------------------------------

GET_NODE = """
MATCH (n:KnowledgeNode {id: $id})
RETURN n
""".strip()
"""단일 노드 조회. 없으면 빈 결과."""


GET_NEIGHBORS = """
MATCH (n:KnowledgeNode {id: $id})-[r:RELATION]-(m:KnowledgeNode)
WHERE $edge_type IS NULL OR r.edge_type = $edge_type
RETURN m AS neighbor, r.edge_type AS edge_type, r.weight AS weight
ORDER BY r.weight DESC
LIMIT $limit
""".strip()
"""주어진 노드의 이웃을 가중치 내림차순으로 조회.

edge_type 파라미터가 NULL 이면 모든 타입을 본다. 특정 타입만 필터링하려면
파라미터로 명시적으로 넘긴다 (예: "EXTENDS" 만 보고 싶을 때).
"""


# ---------------------------------------------------------------------------
# 인덱스 / 제약 (기동 시 멱등 적용)
# ---------------------------------------------------------------------------

CREATE_NODE_INDEX = """
CREATE CONSTRAINT knowledge_node_id_unique IF NOT EXISTS
FOR (n:KnowledgeNode) REQUIRE n.id IS UNIQUE
""".strip()
"""KnowledgeNode.id 의 유일성 제약. 자동으로 인덱스도 생성된다.

기동 시 매번 안전하게 적용 가능 — 이미 있으면 무시된다(IF NOT EXISTS).
"""


CREATE_EDGE_INDEX = """
CREATE INDEX relation_type_index IF NOT EXISTS
FOR ()-[r:RELATION]-() ON (r.edge_type)
""".strip()
"""RELATION 엣지의 edge_type 속성에 인덱스 — GET_NEIGHBORS 같은 타입 필터
쿼리의 성능 보장. 기동 시 멱등 적용.
"""
