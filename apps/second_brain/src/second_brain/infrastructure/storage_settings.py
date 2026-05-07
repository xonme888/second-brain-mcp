"""로컬 영속 디렉토리 설정.

Chroma 의 vector store 같이 디렉토리에 영속하는 어댑터들의 위치를 한 곳에서
설정한다. cwd 가 어디든 동일한 데이터에 접근하도록 절대 경로 사용을 권장.
"""

from __future__ import annotations

from pathlib import Path

from shared.settings import BaseAppSettings


class StorageSettings(BaseAppSettings):
    """로컬 디스크 영속 디렉토리 설정.

    chroma_persist_dir 미설정 시 기본값은 cwd 의 ./.secondbrain-data/chroma —
    개발 편의용. 운영(또는 본인 일상 사용) 에서는 환경변수로 절대 경로를 주는
    것이 권장된다 (예: /Users/me/.second-brain/chroma).
    """

    chroma_persist_dir: Path = Path("./.secondbrain-data/chroma")

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_")
