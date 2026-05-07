"""Settings 베이스 클래스의 동작 계약을 검증한다.

이 테스트들은 도메인 패키지가 BaseAppSettings 를 상속해 자기 영역 설정을
정의했을 때 환경변수 접두사 기반 로딩, 미설정 필드 기본값, 강제 타입 검증이
일관되게 동작함을 보장한다.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from shared.settings import BaseAppSettings


class _샘플_도메인_설정(BaseAppSettings):
    """테스트용 가짜 도메인 설정 — 접두사 SAMPLE_ 로 환경변수를 받는다."""

    api_key: str
    timeout_seconds: int = 30

    model_config = BaseAppSettings.model_config_with_prefix("SAMPLE_")


class Test_환경변수_접두사_로딩:
    """도메인별 접두사로 환경변수를 격리해 로딩한다."""

    def test_접두사_붙은_환경변수에서_값을_읽는다(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given — SAMPLE_API_KEY 와 SAMPLE_TIMEOUT_SECONDS 가 환경에 있다
        monkeypatch.setenv("SAMPLE_API_KEY", "sk-test-1234")
        monkeypatch.setenv("SAMPLE_TIMEOUT_SECONDS", "60")

        # When — 설정 객체를 만든다
        settings = _샘플_도메인_설정()

        # Then — 환경변수 값이 그대로 들어가 있다
        assert settings.api_key == "sk-test-1234"
        assert settings.timeout_seconds == 60

    def test_접두사_없는_환경변수는_무시한다(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given — 접두사 없는 동명 환경변수만 있다 (다른 도메인 것일 수 있음)
        monkeypatch.delenv("SAMPLE_API_KEY", raising=False)
        monkeypatch.setenv("API_KEY", "이 값은 무시되어야 한다")

        # When / Then — 필수 필드 누락으로 검증 실패
        with pytest.raises(ValidationError):
            _샘플_도메인_설정()


class Test_기본값_적용:
    """미설정 필드는 클래스에 선언된 기본값을 사용한다."""

    def test_타임아웃_미설정시_30초_기본값(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given — 필수 필드만 환경에 있고 timeout_seconds 는 없다
        monkeypatch.setenv("SAMPLE_API_KEY", "sk-test")
        monkeypatch.delenv("SAMPLE_TIMEOUT_SECONDS", raising=False)

        # When
        settings = _샘플_도메인_설정()

        # Then — 클래스 기본값 30 이 적용된다
        assert settings.timeout_seconds == 30


class Test_타입_검증:
    """문자열 환경변수가 잘못된 타입이면 즉시 실패한다."""

    def test_정수_필드에_숫자가_아닌_문자열이_들어오면_실패(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given — timeout_seconds 에 정수로 변환 불가능한 값
        monkeypatch.setenv("SAMPLE_API_KEY", "sk-test")
        monkeypatch.setenv("SAMPLE_TIMEOUT_SECONDS", "삼십초")

        # When / Then — pydantic 이 타입 변환 실패로 막아준다
        with pytest.raises(ValidationError):
            _샘플_도메인_설정()


class Test_필수_필드_검증:
    """필수 필드(기본값 없음)가 비면 명확하게 실패한다."""

    def test_api_key_누락시_명확한_에러(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given — api_key 환경변수 부재
        monkeypatch.delenv("SAMPLE_API_KEY", raising=False)

        # When / Then — ValidationError 가 발생하고 메시지에 필드명이 포함된다
        with pytest.raises(ValidationError) as exc_info:
            _샘플_도메인_설정()
        assert "api_key" in str(exc_info.value)
