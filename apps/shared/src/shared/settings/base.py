"""모든 도메인 설정의 출발점이 되는 BaseAppSettings.

본 프로젝트의 모든 환경변수 로딩은 pydantic-settings 의 BaseSettings 위에
얇은 컨벤션을 얹어 일관된 방식으로 다룬다. 도메인 패키지(refund, second_brain
등) 는 이 클래스를 상속해서 자기 영역의 Settings 를 정의하며, 환경변수
접두사로 도메인 간 충돌을 막는다.

사용 예:
    class SecondBrainSettings(BaseAppSettings):
        neo4j_uri: str
        anthropic_api_key: str

        model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_")

    # 환경변수 SECONDBRAIN_NEO4J_URI, SECONDBRAIN_ANTHROPIC_API_KEY 로 로딩됨

`os.getenv` 나 `python-dotenv` 직접 호출은 본 프로젝트에서 금지된다 (메모리
feedback_python_settings 참조). 모든 설정 진입점은 이 클래스를 거친다.

`.env` 파일은 cwd 부터 위로 부모 디렉토리들을 차례로 검색해서 첫 번째로
발견된 파일을 사용한다 — 모노레포에서 어느 패키지 디렉토리에서 실행하더라도
프로젝트 루트의 .env 를 자동으로 찾는다.
"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_env_files() -> list[str]:
    """cwd 부터 부모 디렉토리들을 따라 올라가며 .env 후보 경로 목록을 만든다.

    pydantic-settings 의 env_file 은 list 를 받으면 뒤쪽 파일이 앞쪽을 덮어쓴다.
    그래서 가장 가까운(=cwd) .env 가 가장 우선되도록 부모 → cwd 순서로 정렬해서
    돌려준다.

    실제 파일 존재 여부와 무관하게 후보 경로를 모두 넘긴다 — 없는 파일은
    pydantic-settings 가 조용히 무시한다. 이렇게 하면 cwd 가 바뀌어도(uv run
    --directory 등) 같은 함수가 매번 새 후보 목록을 만들 수 있다.
    """
    cwd = Path.cwd()
    # 부모 → cwd 순서 (먼 부모가 먼저, 가까운 cwd 가 마지막)
    candidates = [cwd, *cwd.parents]
    # 후보 중 실제로 존재하는 .env 만 추리고, 가까운 것이 마지막에 오도록 역정렬
    found = [str(p / ".env") for p in reversed(candidates) if (p / ".env").exists()]
    return found or [".env"]  # 못 찾았으면 cwd 의 .env 시도 (없어도 무시됨)


class BaseAppSettings(BaseSettings):
    """본 프로젝트의 모든 도메인 Settings 의 베이스 클래스.

    표준 컨벤션을 모아 둔다.
    - `.env` 파일을 자동으로 찾는다 — cwd 부터 부모 디렉토리로 거슬러 올라가며.
    - 환경변수와 `.env` 파일의 키는 대소문자 구분 없이 매칭된다.
    - 정의되지 않은 추가 필드(extra)는 무시한다 — 도메인 간에 같은 .env 파일을
      공유해도 서로의 키에 영향을 주지 않게 한다.
    - 필드 누락 / 타입 불일치는 pydantic 이 ValidationError 로 막아 준다.

    도메인별로 환경변수 접두사를 분리하려면 서브클래스에서 `model_config` 를
    `model_config_with_prefix("DOMAIN_")` 로 설정한다.
    """

    model_config = SettingsConfigDict(
        env_file=_find_env_files(),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @classmethod
    def model_config_with_prefix(cls, prefix: str) -> SettingsConfigDict:
        """도메인 접두사를 적용한 SettingsConfigDict 를 만들어 돌려준다.

        서브클래스는 이 메서드 결과를 자기 `model_config` 로 지정해서 환경변수
        접두사를 명시한다. 베이스의 다른 컨벤션(.env 자동 탐색, 대소문자, extra
        무시) 은 그대로 유지된다.

        `_find_env_files()` 는 호출 시점에 다시 평가되므로 cwd 가 바뀌어도
        매번 적절한 .env 후보가 들어간다.

        예) `model_config = BaseAppSettings.model_config_with_prefix("SAMPLE_")`
            → 환경변수 `SAMPLE_API_KEY` 가 필드 `api_key` 로 매핑됨.
        """
        return SettingsConfigDict(
            env_file=_find_env_files(),
            env_file_encoding="utf-8",
            case_sensitive=False,
            extra="ignore",
            env_prefix=prefix,
        )
