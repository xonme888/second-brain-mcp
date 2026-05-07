"""도메인 무관 공통 값 타입.

여기 정의된 타입은 어떤 도메인에서도 그대로 가져다 쓸 수 있는 일반
식별자·열거값·벡터·민감도 표지다. frozen 으로 불변이며 잘못된 값을
만들면 즉시 예외로 실패해서 도메인 안쪽으로 잘못된 상태가 새지 않게 한다.

표준 라이브러리만 사용한다 — pydantic 같은 외부 의존을 끌어들이지 않는다.
이는 도메인 레이어가 프레임워크 독립이어야 한다는 헥사고날 원칙을 따르기
위한 의식적 선택이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal, NewType, TypeAlias

# ---------------------------------------------------------------------------
# Sensitivity — LLM 라우팅과 Obsidian export 의 게이트가 되는 분류
# ---------------------------------------------------------------------------

Sensitivity: TypeAlias = Literal["public", "private"]
"""콘텐츠의 민감도 표지.

- "public": 외부 API(Anthropic / OpenAI 등) 호출 가능, Obsidian vault export
  가능.
- "private": 외부 호출 절대 금지, 로컬 LLM(Ollama) 만, vault export 차단.

이 두 값은 본 프로젝트 전반의 핵심 정책 게이트라 다른 임의의 문자열을
허용하지 않는다. mypy/타입 체크 단계에서 잘못된 값을 막는다.
"""


def is_public(sensitivity: Sensitivity) -> bool:
    """주어진 민감도 표지가 외부 호출 허용 등급인지 판별한다."""
    return sensitivity == "public"


def is_private(sensitivity: Sensitivity) -> bool:
    """주어진 민감도 표지가 민감 등급(외부 호출 금지) 인지 판별한다."""
    return sensitivity == "private"


# ---------------------------------------------------------------------------
# 식별자 NewType — 의미가 다른 문자열을 정적으로 분리한다
# ---------------------------------------------------------------------------

NodeId = NewType("NodeId", str)
"""지식 그래프 노드의 식별자. 런타임에는 문자열이지만 RunId 등과 혼용 불가."""

RunId = NewType("RunId", str)
"""캡처/회상 한 사이클을 묶는 실행 식별자. 로깅 컨텍스트의 핵심 키."""

CardId = NewType("CardId", str)
"""curator 가 만든 요약 카드의 식별자."""

EdgeId = NewType("EdgeId", str)
"""두 노드 사이 엣지의 식별자."""


# ---------------------------------------------------------------------------
# EdgeType — 지식 그래프의 typed edge 종류
# ---------------------------------------------------------------------------


class EdgeType(str, Enum):
    """지식 그래프 엣지의 의미적 분류.

    Neo4j 에서는 관계 라벨로 표현되며(`(:Node)-[:IS_A]->(:Node)`) Obsidian
    export 시 frontmatter 에 보존된다. Obsidian Graph View 자체는 untyped
    wikilink 만 보지만, 시스템 쪽 Cypher 쿼리는 타입을 활용해 정밀한 다중 홉
    질의를 한다.

    여기 정의되지 않은 임의의 엣지 타입은 만들 수 없다 — 새 타입이 필요하면
    이 enum 에 명시적으로 추가한 뒤 사용한다.
    """

    IS_A = "IS_A"
    """상위 개념 관계. 예) 확증편향 IS_A 인지편향."""

    EXTENDS = "EXTENDS"
    """기존 자료의 논점을 확장·심화하는 관계. 예) 새 영상 EXTENDS 작년 메모."""

    CONTRADICTS = "CONTRADICTS"
    """기존 자료의 주장과 충돌·반박하는 관계."""

    TAUGHT_BY = "TAUGHT_BY"
    """저자/강연자 등 출처 인물과의 관계."""

    RELATED = "RELATED"
    """가벼운 의미적 유사도 — IS_A / EXTENDS 등으로 분류 어려울 때 기본값."""


# ---------------------------------------------------------------------------
# Vector — 임베딩 결과를 감싸는 불변 값 객체
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Vector:
    """임베딩 모델이 생성한 고정 차원의 부동소수 벡터.

    list 가 아니라 tuple 로 보관해 frozen dataclass 의 불변성을 진짜로
    보장한다(list 는 내부 변경이 가능). 빈 벡터는 의미가 없으므로 생성 시
    거부한다.

    벡터 연산(코사인 유사도 등) 은 인프라 어댑터(Chroma 등) 가 책임지며
    이 값 객체 자체에는 들어가지 않는다 — 도메인은 벡터의 표상만 안다.
    """

    values: tuple[float, ...]

    def __post_init__(self) -> None:
        """생성 직후 호출되어 차원이 0 이상인지 확인한다."""
        if len(self.values) == 0:
            raise ValueError("Vector 는 빈 시퀀스로 만들 수 없다")

    @property
    def dim(self) -> int:
        """벡터의 차원 수를 돌려준다."""
        return len(self.values)
