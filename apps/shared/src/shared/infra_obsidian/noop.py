"""NoopObsidianAdapter — Obsidian export 비활성화 모드.

vault_path 가 미설정인 경우 호출 측이 이 어댑터를 사용한다. 모든 요청을
조용히 통과시켜 시스템이 Obsidian 없이도 정상 동작하게 한다.

이 어댑터의 존재로 도메인 레이어는 "vault 가 있는지 없는지" 를 신경쓰지
않고 항상 ObsidianExporterPort 를 호출할 수 있다 — 분기는 어댑터 선택 시점
(factory / DI) 에서만 일어난다.
"""

from __future__ import annotations

from shared.infra_obsidian.exportable import ExportableCard, ExportResult


class NoopObsidianAdapter:
    """Obsidian export 비활성 어댑터 — 모든 호출이 no-op."""

    async def export_card(self, *, card: ExportableCard) -> ExportResult:
        """카드를 무시하고 skipped=True 로 즉시 반환한다."""
        return ExportResult(
            skipped=True,
            reason="Obsidian vault 가 설정되지 않아 export 비활성화",
            file_path=None,
        )

    async def delete_card(self, *, card_id: str) -> ExportResult:
        """삭제 요청도 무시하고 skipped=True 로 반환한다."""
        return ExportResult(
            skipped=True,
            reason="Obsidian vault 가 설정되지 않아 export 비활성화",
            file_path=None,
        )
