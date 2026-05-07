"""Neo4j AsyncDriver 의 lifespan 관리와 헬스체크.

driver 자체 생성/소멸은 호출 측(orchestrator main 의 lifespan) 이 책임지지만,
헬스체크와 idempotent 인덱스 초기화는 여기 헬퍼로 모아 둔다 — 어디서 주입
되더라도 같은 부팅 동작이 보장된다.
"""

from __future__ import annotations

from neo4j import AsyncDriver, AsyncGraphDatabase

from shared.infra_neo4j.exceptions import Neo4jUnavailableError
from shared.infra_neo4j.queries import CREATE_EDGE_INDEX, CREATE_NODE_INDEX
from shared.infra_neo4j.settings import Neo4jSettings


def make_driver(*, settings: Neo4jSettings) -> AsyncDriver:
    """주입된 Settings 로 Neo4j AsyncDriver 인스턴스를 만든다.

    driver 자체는 close 가 필요하므로 호출 측이 lifespan / async with 로 관리.
    """
    return AsyncGraphDatabase.driver(
        settings.uri, auth=(settings.user, settings.password)
    )


async def healthcheck(*, driver: AsyncDriver, database: str) -> None:
    """driver 가 실제 연결 가능한지 확인한다.

    실패 시 Neo4jUnavailableError 로 변환 — driver 가 던지는 저수준 예외 (ServiceUnavailable
    등) 를 본 프로젝트의 명확한 예외 타입으로 좁힌다.
    """
    try:
        await driver.verify_connectivity()
    except Exception as exc:
        # 어떤 종류의 driver 예외라도 통합 메시지로 정리
        raise Neo4jUnavailableError(
            uri=str(driver.encrypted) + " (driver 내부)", reason=f"{type(exc).__name__}: {exc}"
        ) from exc


async def initialize_indexes(*, driver: AsyncDriver, database: str) -> None:
    """KnowledgeNode 의 id 유일성 제약과 RELATION 의 edge_type 인덱스를 멱등 생성한다.

    이미 있으면 무시되므로 매 부팅마다 안전하게 호출 가능 (IF NOT EXISTS).
    """
    async with driver.session(database=database) as session:
        await session.run(CREATE_NODE_INDEX)
        await session.run(CREATE_EDGE_INDEX)
