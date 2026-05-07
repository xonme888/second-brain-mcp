"""ObsidianExporterPort — 카드를 Obsidian vault 로 내보내는 어댑터의 인터페이스.

도메인 패키지(또는 오케스트레이터) 가 의존하는 추상화. 구체 구현은 본 패키지
의 MarkdownVaultObsidianAdapter 또는 NoopObsidianAdapter.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.infra_obsidian.exportable import ExportableCard, ExportResult


@runtime_checkable
class ObsidianExporterPort(Protocol):
    """공개(public) 카드를 Obsidian vault 에 read-only 로 내보내는 어댑터.

    민감(private) 카드가 들어오면 진입 즉시 무시되며 vault 에는 아무 파일도
    만들어지지 않는다. 도메인 레이어는 vault 경로를 알지 못하며, 경로는 어댑터
    구현체가 환경변수로 받는다. 양방향 sync 는 하지 않으므로 vault 안에서
    사용자가 편집한 변경은 시스템 쪽으로 다시 흘러오지 않는다.
    """

    async def export_card(self, *, card: ExportableCard) -> ExportResult:
        """카드 한 장을 vault 디렉토리에 마크다운 파일로 쓴다.

        파일명에는 card.id 가 접미사로 붙어 사용자의 기존 노트와 충돌하지
        않는다. frontmatter 에 sensitivity, tags, 생성 출처가 들어가며 본문
        끝에는 연결된 다른 카드로 가는 wikilink 가 나열된다. private 카드가
        들어오면 파일을 만들지 않고 ExportResult.skipped=True 로 즉시 반환한다.
        """
        ...

    async def delete_card(self, *, card_id: str) -> ExportResult:
        """주어진 card_id 의 vault 파일을 삭제한다.

        존재하지 않으면 조용히 통과한다 (skipped=False, file_path=None).
        Noop 어댑터에서는 항상 skipped=True 로 반환한다.
        """
        ...
