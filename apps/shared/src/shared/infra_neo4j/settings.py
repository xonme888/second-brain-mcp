"""Neo4jSettings — Neo4j 연결 정보를 환경변수에서 받는다.

`SECONDBRAIN_NEO4J_` 접두사로 환경변수를 받아 신뢰성 있게 검증된 연결 정보를
어댑터에 주입한다. 사용자(본인) 의 로컬 Docker / Neo4j Desktop 인스턴스를
기본 가정으로 한다 — 외부 호스팅 Neo4j Aura 등도 같은 Settings 로 동작한다.
"""

from __future__ import annotations

from shared.settings import BaseAppSettings


class Neo4jSettings(BaseAppSettings):
    """Neo4j bolt 연결 설정.

    필수: uri, user, password.
    선택: database (기본값 "neo4j" — Community Edition 의 기본 DB 명).
    """

    uri: str
    user: str
    password: str
    database: str = "neo4j"

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_NEO4J_")
