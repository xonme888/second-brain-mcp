"""Neo4j 인프라 관련 예외 타입.

호출자가 catch 할 명확한 의미의 예외만 정의한다. driver 가 던지는 저수준
예외는 어댑터 진입점에서 이 타입으로 변환된다.
"""

from __future__ import annotations


class Neo4jUnavailableError(RuntimeError):
    """Neo4j 인스턴스에 연결할 수 없거나 헬스체크가 실패했음을 알린다.

    오케스트레이터 기동 시 헬스체크가 이 예외를 잡으면 시스템 전체가 명확한
    에러로 멈춰야 한다 — 그래프는 본 시스템의 핵심이므로 graceful degradation
    이 의미가 없다.
    """

    def __init__(self, *, uri: str, reason: str) -> None:
        super().__init__(
            f"Neo4j 에 연결할 수 없습니다: {uri} (이유: {reason}). "
            f"`docker compose up -d neo4j` 또는 Neo4j Desktop 이 기동 중인지 확인하세요."
        )
        self.uri = uri
        self.reason = reason
