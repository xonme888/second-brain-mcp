"""structlog 기반 구조화 로깅 베이스.

본 프로젝트의 모든 로그는 JSON 한 줄 형식으로 출력되며 운영자나 면접관이
잘 알아볼 수 있도록 timestamp / level / event 가 항상 들어간다. 그 위에
도메인 흐름을 추적하기 위한 표준 필드 셋(아래) 이 컨벤션으로 정해져 있어
오케스트레이터의 한 호출이 어디로 흘렀는지 한눈에 보인다.

표준 필드 (TRD §6.2 / 메모리 project_llm_routing 정렬):
- run_id: 한 호출의 식별자. 캡처/회상 한 사이클을 묶는다.
- task_id: A2A Task 의 식별자.
- tool: MCP 도구 이름 (예: "classifier", "embedding").
- skill: A2A skill 이름 (예: "capture", "curate").
- step: 도구/skill 안의 세부 단계 이름.
- duration_ms: 단계 소요 시간 (정수 ms).
- sensitivity: "public" | "private". LLM 라우팅 게이트 추적용.
- llm_used: "anthropic" | "ollama" | "fake" 등. sensitivity 와 짝을 이뤄
  "어떤 LLM 으로 갔는가" 를 명확히 한다.

사용 패턴은 두 가지:
1. 모듈 진입점에서 한 번만 `configure_logging()` 호출.
2. 각 모듈에서 `log = get_logger(__name__)` 으로 로거를 얻어 `log.info(...)` 호출.
컨텍스트(run_id, tool 등) 는 `bind_context(run_id=...)` 로 바인딩하면 그
시점 이후 같은 task 내 모든 로그에 자동 포함된다.
"""

from __future__ import annotations

import logging
import sys
from typing import IO, Any

import structlog


def configure_logging(*, stream: IO[str] | None = None, level: str = "INFO") -> None:
    """structlog 와 표준 logging 을 본 프로젝트의 컨벤션으로 초기화한다.

    한 번만 호출하면 된다. 보통 애플리케이션 진입점(FastAPI lifespan, MCP 서버
    main 등) 에서 호출한다. 테스트는 임의의 스트림을 줄 수 있어서 출력 캡처가
    가능하다.

    매 호출마다 contextvars 의 누적된 컨텍스트는 비워진다. 한 테스트가 다음
    테스트의 컨텍스트에 영향을 주지 않게 하기 위함이다.
    """
    target_stream = stream if stream is not None else sys.stdout

    # 표준 logging 을 structlog 가 가로채도록 핸들러를 한 개 강제로 단다.
    # 기존 핸들러가 있으면 비우고 우리 것만 둔다 — 테스트 간 누적 방지.
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(target_stream)
    handler.setLevel(level)
    root.addHandler(handler)
    root.setLevel(level)

    structlog.contextvars.clear_contextvars()

    structlog.configure(
        processors=[
            # contextvars 로 바인딩된 키들을 모든 로그에 자동 합친다
            structlog.contextvars.merge_contextvars,
            # 호출 시점의 timestamp 를 ISO-8601 로 박는다
            structlog.processors.TimeStamper(fmt="iso"),
            # log.info / log.warning 등을 "level" 필드로 정규화
            structlog.stdlib.add_log_level,
            # 마지막으로 JSON 한 줄로 직렬화
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        # 표준 logging 통해 출력 — handler 가 우리가 단 stream 으로 흘림
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str) -> Any:
    """구조화 로깅용 logger 를 돌려준다.

    name 은 보통 모듈 경로(__name__) 를 그대로 넘긴다. 반환 타입은 structlog
    의 BoundLogger 인데, 정적 타입 추적이 까다로워 Any 로 표기했다 — 동적
    체이닝(.bind, .info, ...) 이 사용처에서 그대로 통한다.
    """
    return structlog.get_logger(name)


def bind_context(**fields: Any) -> None:
    """현재 비동기 컨텍스트(asyncio task / thread) 에 키-값을 바인딩한다.

    이후 같은 컨텍스트에서 발생하는 모든 로그에 자동으로 합쳐진다. 캡처
    오케스트레이터의 한 호출 시작 시점에 run_id 등을 바인딩해 두면 7단계
    하위 도구 호출 로그를 후처리에서 묶기 쉽다.
    """
    structlog.contextvars.bind_contextvars(**fields)


def clear_context() -> None:
    """현재 컨텍스트의 바인딩을 모두 비운다.

    한 호출이 끝나면 호출자가 명시적으로 호출하는 게 안전하다 — 테스트에서도
    셋업/티어다운에 사용한다.
    """
    structlog.contextvars.clear_contextvars()
