"""Neo4j 인프라 골격(Settings, queries 모듈, 예외) 의 동작 계약.

이 단계에서는 실제 driver 연결은 다루지 않는다 — driver wrapping 은 KnowledgeGraph
어댑터 구현 단계에서 진짜 driver 와 함께 추가된다. 여기서는 환경변수 로딩과
Cypher 쿼리 모듈의 구조, 헬스체크 예외 클래스가 의도대로 정의됐는지만 본다.
"""

from __future__ import annotations

import pytest

from shared.infra_neo4j import (
    Neo4jSettings,
    Neo4jUnavailableError,
    queries,
)


class Test_Neo4jSettings_환경변수_로딩:
    """SECONDBRAIN_NEO4J_ 접두사로 연결 정보를 받는다."""

    def test_정상_로딩(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given
        monkeypatch.setenv("SECONDBRAIN_NEO4J_URI", "bolt://localhost:7687")
        monkeypatch.setenv("SECONDBRAIN_NEO4J_USER", "neo4j")
        monkeypatch.setenv("SECONDBRAIN_NEO4J_PASSWORD", "test-password")

        # When
        settings = Neo4jSettings()

        # Then
        assert settings.uri == "bolt://localhost:7687"
        assert settings.user == "neo4j"
        assert settings.password == "test-password"
        assert settings.database == "neo4j"  # 기본값

    def test_database_커스텀_값(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given
        monkeypatch.setenv("SECONDBRAIN_NEO4J_URI", "bolt://localhost:7687")
        monkeypatch.setenv("SECONDBRAIN_NEO4J_USER", "neo4j")
        monkeypatch.setenv("SECONDBRAIN_NEO4J_PASSWORD", "test")
        monkeypatch.setenv("SECONDBRAIN_NEO4J_DATABASE", "secondbrain")

        # When
        settings = Neo4jSettings()

        # Then
        assert settings.database == "secondbrain"


class Test_Cypher_쿼리_모듈:
    """모든 Cypher 는 queries 모듈에 상수로 정의된다 — 인라인 문자열 금지."""

    def test_핵심_쿼리_상수가_존재한다(self) -> None:
        # 노드/엣지 upsert, 검색용 핵심 상수가 모두 정의되어 있어야 한다
        for name in [
            "UPSERT_NODE",
            "UPSERT_EDGE",
            "GET_NODE",
            "GET_NEIGHBORS",
            "CREATE_NODE_INDEX",
            "CREATE_EDGE_INDEX",
        ]:
            value = getattr(queries, name, None)
            assert value is not None, f"queries.{name} 가 정의되어 있지 않다"
            assert isinstance(value, str), f"queries.{name} 는 str 이어야 한다"
            assert len(value.strip()) > 0, f"queries.{name} 가 비어 있다"

    def test_idempotent_제약_쿼리(self) -> None:
        """기동 시 멱등 적용 가능한 CREATE CONSTRAINT/INDEX 패턴인지 확인."""
        assert "IF NOT EXISTS" in queries.CREATE_NODE_INDEX
        assert "IF NOT EXISTS" in queries.CREATE_EDGE_INDEX


class Test_헬스체크_예외:
    """Neo4j 미기동/연결 실패 상황을 명확한 예외 타입으로 표현한다."""

    def test_예외_생성_가능(self) -> None:
        # Given / When
        err = Neo4jUnavailableError(uri="bolt://localhost:7687", reason="연결 거부")

        # Then
        assert "bolt://localhost:7687" in str(err)
        assert "연결 거부" in str(err)
        assert isinstance(err, RuntimeError)
