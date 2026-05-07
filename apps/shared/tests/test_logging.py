"""구조화 로깅 베이스의 동작 계약을 검증한다.

본 프로젝트의 모든 로그는 structlog 로 JSON 형태로 출력되며 표준 필드 셋
(run_id, task_id, tool, skill, step, duration_ms, sensitivity, llm_used) 을
일관되게 사용한다. 이 테스트들은 configure_logging() 호출 이후 get_logger()
로 만든 로거가 그 컨벤션을 따르는지 확인한다.
"""

from __future__ import annotations

import io
import json

import pytest

from shared.observability import configure_logging, get_logger


@pytest.fixture
def 로그_캡처() -> io.StringIO:
    """JSON 로그를 캡처할 메모리 스트림을 만들어 로깅 시스템에 연결한다.

    각 테스트마다 새 스트림을 주고, configure_logging 이 그 스트림으로
    로그를 흘리게 한다. 다른 테스트의 로그 상태에 의존하지 않도록 매번
    독립적으로 셋업한다.
    """
    stream = io.StringIO()
    configure_logging(stream=stream)
    return stream


def _스트림에서_로그_dict_파싱(stream: io.StringIO) -> list[dict]:
    """캡처 스트림의 모든 JSON 라인을 파싱해서 dict 리스트로 돌려준다."""
    raw = stream.getvalue().strip()
    if not raw:
        return []
    return [json.loads(line) for line in raw.splitlines()]


class Test_기본_로그_포맷:
    """모든 로그는 JSON 형태이며 timestamp, level, event 필드를 가진다."""

    def test_info_로그가_JSON으로_출력된다(self, 로그_캡처: io.StringIO) -> None:
        # Given — 로거를 가져온다
        log = get_logger("test")

        # When — info 로그를 한 줄 남긴다
        log.info("테스트 메시지", custom="값")

        # Then — JSON 한 줄이 캡처되고 필수 필드가 모두 들어 있다
        logs = _스트림에서_로그_dict_파싱(로그_캡처)
        assert len(logs) == 1
        record = logs[0]
        assert record["event"] == "테스트 메시지"
        assert record["level"] == "info"
        assert record["custom"] == "값"
        assert "timestamp" in record


class Test_표준_컨텍스트_필드:
    """structlog 의 contextvars 로 표준 필드를 바인딩하면 이후 모든 로그에 자동 포함된다."""

    def test_바인딩한_run_id가_뒤따르는_로그에_자동_포함된다(
        self, 로그_캡처: io.StringIO
    ) -> None:
        # Given — 로거에 run_id 를 바인딩한다
        from shared.observability.logging import bind_context, clear_context

        clear_context()
        bind_context(run_id="run-001", tool="classifier")

        log = get_logger("test")

        # When — 두 번 로그를 남긴다
        log.info("첫 번째")
        log.info("두 번째", step="extract")

        # Then — 두 로그 모두 run_id 와 tool 필드를 갖는다
        logs = _스트림에서_로그_dict_파싱(로그_캡처)
        assert len(logs) == 2
        for record in logs:
            assert record["run_id"] == "run-001"
            assert record["tool"] == "classifier"
        assert logs[1]["step"] == "extract"

        clear_context()


class Test_민감도_필드_표시:
    """LLM 라우팅 결과를 추적하기 위한 sensitivity / llm_used 필드 컨벤션."""

    def test_sensitivity와_llm_used를_같이_남긴다(self, 로그_캡처: io.StringIO) -> None:
        # Given
        log = get_logger("router")

        # When — 라우팅 결정을 남기는 가상 시점
        log.info("LLM 디스패치", sensitivity="private", llm_used="ollama")

        # Then
        record = _스트림에서_로그_dict_파싱(로그_캡처)[0]
        assert record["sensitivity"] == "private"
        assert record["llm_used"] == "ollama"


class Test_레벨별_로그:
    """warning, error 레벨 로그가 정상 출력된다."""

    def test_warning과_error_레벨이_정확히_표시된다(self, 로그_캡처: io.StringIO) -> None:
        # Given
        log = get_logger("test")

        # When
        log.warning("주의 메시지")
        log.error("에러 메시지", error_code=500)

        # Then
        logs = _스트림에서_로그_dict_파싱(로그_캡처)
        assert logs[0]["level"] == "warning"
        assert logs[1]["level"] == "error"
        assert logs[1]["error_code"] == 500
