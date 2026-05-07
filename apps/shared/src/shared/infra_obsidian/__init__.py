"""infra_obsidian — 지식 카드를 Obsidian vault 로 read-only 내보내는 어댑터.

ObsidianExporterPort 를 만족하는 두 구현을 제공한다:
- MarkdownVaultObsidianAdapter — vault 경로가 설정된 경우. 마크다운 파일로
  export, public 카드만, private 은 진입 즉시 무시.
- NoopObsidianAdapter — vault 경로가 미설정인 경우 자동 적용. 모든 호출이
  no-op 으로 통과 (시스템은 정상 동작).

설계 원칙:
- 도메인 레이어는 vault 경로를 알지 못한다 — 어댑터가 환경변수로 받는다.
- 양방향 sync 안 함 — vault 안에서 사용자가 편집한 변경은 시스템으로 흘러
  오지 않는다.
- 같은 sensitivity 게이트가 LLM 라우팅과 Obsidian export 양쪽에서 적용된다.
"""

from shared.infra_obsidian.exportable import ExportableCard, ExportResult
from shared.infra_obsidian.markdown_vault import MarkdownVaultObsidianAdapter
from shared.infra_obsidian.noop import NoopObsidianAdapter
from shared.infra_obsidian.port import ObsidianExporterPort
from shared.infra_obsidian.settings import ObsidianSettings

__all__ = [
    "ExportableCard",
    "ExportResult",
    "MarkdownVaultObsidianAdapter",
    "NoopObsidianAdapter",
    "ObsidianExporterPort",
    "ObsidianSettings",
]
