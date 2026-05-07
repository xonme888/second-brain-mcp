"""ObsidianSettings — vault 디렉토리 경로를 환경변수에서 받는다.

vault_path 가 미설정이면 NoopObsidianAdapter 가 자동 적용되어 시스템은
정상 동작한다 — Obsidian 사용 자체가 선택 사항이라 강제하지 않는다.
"""

from __future__ import annotations

from pathlib import Path

from shared.settings import BaseAppSettings


class ObsidianSettings(BaseAppSettings):
    """Obsidian vault export 설정.

    vault_path: vault 디렉토리의 절대 경로. 미설정 시 None — 이 경우 호출
    측에서 NoopObsidianAdapter 를 사용해야 한다 (factory 또는 DI 에서 분기).
    """

    vault_path: Path | None = None

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_OBSIDIAN_")
