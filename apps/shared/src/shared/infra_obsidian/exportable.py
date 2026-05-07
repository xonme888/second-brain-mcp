"""Obsidian export 가 받아들이는 카드의 구조적 타입.

도메인 패키지의 Card 엔티티가 이 Protocol 의 필드를 가지고 있으면 자동으로
export 가능하다 (구조적 타이핑). Adapter 가 도메인 Card 클래스를 직접
import 하면 의존성 방향이 뒤집히므로 이 추상화로 분리한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from shared.domain.values import Sensitivity


@runtime_checkable
class ExportableCard(Protocol):
    """Obsidian vault 로 내보낼 수 있는 카드의 최소 구조.

    도메인의 구체 Card 엔티티가 이 필드들을 모두 갖추면 export 대상이 된다.
    추가 필드(생성 시각, 평가 이력 등) 는 도메인이 자유롭게 가질 수 있지만
    여기 정의된 것만 export 에 사용된다.

    sensitivity 가 핵심 게이트 — private 인 카드는 어댑터가 진입 즉시 무시한다.
    """

    @property
    def id(self) -> str:
        """카드의 안정적 식별자. vault 파일명 접미사로 쓰인다."""
        ...

    @property
    def title(self) -> str:
        """카드 제목. vault 파일명 슬러그 생성에 사용."""
        ...

    @property
    def summary(self) -> str:
        """카드 본문 요약. vault 파일의 주 내용."""
        ...

    @property
    def tags(self) -> list[str]:
        """태그 목록. frontmatter 의 tags 로 박힌다."""
        ...

    @property
    def sensitivity(self) -> Sensitivity:
        """공개/민감 분류. private 이면 어댑터가 즉시 skip 한다."""
        ...

    @property
    def source_uri(self) -> str | None:
        """카드의 원본 출처 (URL 등). 없으면 None."""
        ...

    @property
    def linked_card_ids(self) -> list[str]:
        """이 카드와 연결된 다른 카드 id 목록. wikilink 로 변환된다."""
        ...


@dataclass(frozen=True, slots=True)
class ExportResult:
    """export 시도의 결과.

    skipped 가 True 면 어댑터가 의도적으로 작업을 건너뛴 경우를 의미한다
    (private 카드, vault 미설정 등). reason 으로 이유를 명시한다. 정상 작성 시
    file_path 가 채워진다.
    """

    skipped: bool
    reason: str | None = None
    file_path: Path | None = None
