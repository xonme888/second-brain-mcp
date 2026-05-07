"""Settings 베이스 — 모든 도메인 설정의 출발점.

이 패키지는 pydantic-settings 의 BaseSettings 위에 본 프로젝트의 표준
컨벤션을 얹는다. 도메인 패키지는 여기서 제공하는 BaseAppSettings 를
상속해서 자기 영역의 설정 클래스를 만든다.
"""

from shared.settings.base import BaseAppSettings

__all__ = ["BaseAppSettings"]
