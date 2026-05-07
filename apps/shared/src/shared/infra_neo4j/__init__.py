"""infra_neo4j — Neo4j 연결 토대.

이 단계에서는 Settings, Cypher 쿼리 상수 모듈, 헬스체크 예외 등 driver
없이도 정의 가능한 골격만 제공한다. 실제 AsyncDriver wrapping 과 세션 관리는
KnowledgeGraph 어댑터 구현 단계에서 함께 추가된다 — 도메인 패키지가 KnowledgeGraphPort
를 만족시키는 어댑터를 만들 때 여기 Settings 와 queries 를 가져다 쓴다.

Cypher 쿼리는 항상 queries 모듈의 상수로만 정의된다. 인라인 문자열로 Cypher
를 만드는 것은 금지 — TRD §9 grep 게이트로 검증된다.
"""

from shared.infra_neo4j import queries
from shared.infra_neo4j.driver import healthcheck, initialize_indexes, make_driver
from shared.infra_neo4j.exceptions import Neo4jUnavailableError
from shared.infra_neo4j.settings import Neo4jSettings

__all__ = [
    "Neo4jSettings",
    "Neo4jUnavailableError",
    "queries",
    "make_driver",
    "healthcheck",
    "initialize_indexes",
]
