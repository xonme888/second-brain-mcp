"""도메인 공통 값 타입의 동작 계약을 검증한다.

여기서 다루는 타입들은 어떤 도메인(Second Brain / 환불 / 새신자) 에서도
재사용 가능한 일반 식별자·열거값·벡터 표현이다. frozen 으로 불변이며
잘못된 값을 만드려고 하면 즉시 실패한다.
"""

from __future__ import annotations

import pytest

from shared.domain import values
from shared.domain.values import (
    EdgeType,
    NodeId,
    RunId,
    Sensitivity,
    Vector,
    is_private,
    is_public,
)


class Test_Sensitivity_상수:
    """sensitivity 는 'public' 과 'private' 두 값만 허용한다."""

    def test_허용된_두_값을_헬퍼로_판별한다(self) -> None:
        # Given
        public_value: Sensitivity = "public"
        private_value: Sensitivity = "private"

        # When / Then
        assert is_public(public_value) is True
        assert is_private(public_value) is False
        assert is_private(private_value) is True
        assert is_public(private_value) is False


class Test_Vector_생성:
    """Vector 는 float 시퀀스를 감싸는 불변 값 객체다."""

    def test_정상_생성과_길이_확인(self) -> None:
        # Given
        v = Vector(values=(0.1, 0.2, 0.3))

        # When / Then
        assert v.dim == 3
        assert v.values == (0.1, 0.2, 0.3)

    def test_빈_벡터는_허용하지_않는다(self) -> None:
        # When / Then
        with pytest.raises(ValueError):
            Vector(values=())

    def test_생성_후_불변이다(self) -> None:
        # Given
        v = Vector(values=(0.1, 0.2))

        # When / Then — frozen dataclass 라 속성 변경 시 FrozenInstanceError
        from dataclasses import FrozenInstanceError

        with pytest.raises(FrozenInstanceError):
            v.values = (0.3,)  # type: ignore[misc]


class Test_식별자_타입:
    """NodeId, RunId 는 의미 분리를 위한 NewType 기반 식별자다."""

    def test_식별자는_문자열을_감싸지만_의미가_분리된다(self) -> None:
        # Given
        node_id = NodeId("node-001")
        run_id = RunId("run-001")

        # When / Then — 런타임 값은 문자열, 정적 타입은 분리되어 혼용 방지
        assert isinstance(node_id, str)
        assert isinstance(run_id, str)
        assert str(node_id) == "node-001"


class Test_EdgeType_열거형:
    """지식 그래프의 엣지 타입은 미리 정의된 집합에서만 선택한다."""

    def test_표준_엣지_타입이_정의되어_있다(self) -> None:
        # Given / When
        types = {e.value for e in EdgeType}

        # Then — TRD §4.3 에 명시된 핵심 5종 이상
        assert {"IS_A", "EXTENDS", "CONTRADICTS", "TAUGHT_BY", "RELATED"}.issubset(types)

    def test_정의되지_않은_엣지_타입_사용_불가(self) -> None:
        # When / Then
        with pytest.raises(ValueError):
            EdgeType("UNKNOWN_RELATION")


class Test_모듈_공개_API:
    """domain.values 모듈이 의도한 심볼만 외부로 공개한다."""

    def test_핵심_심볼이_모두_export된다(self) -> None:
        # 외부 패키지가 from shared.domain.values import ... 로 가져갈 심볼들
        for name in [
            "Sensitivity",
            "Vector",
            "NodeId",
            "RunId",
            "EdgeType",
            "is_public",
            "is_private",
        ]:
            assert hasattr(values, name), f"{name} 가 values 모듈에 없다"
