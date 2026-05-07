"""각 진입점에서 한 번 호출하는 로깅 셋업 헬퍼.

shared.observability.configure_logging 을 본 도메인의 표준 옵션으로 호출한다.
일반 진입점(uvicorn 등) 은 stdout 으로, MCP stdio 진입점은 반드시 stderr 로
보낸다 — MCP 서버의 stdout 은 JSON-RPC 프로토콜 채널로 점유되어 있어 로그가
섞이면 클라이언트(Claude Code 등) 가 메시지를 파싱하지 못한다.
"""

from __future__ import annotations

import sys

from shared.observability import configure_logging


def configure_logging_for_main() -> None:
    """일반 진입점용 — structlog 를 INFO 레벨로 stdout 에 출력한다.

    uvicorn 으로 띄우는 HTTP 서버나 일반 CLI 에서 사용. stdout 이 사용자에게
    바로 보이므로 가독성이 좋다.
    """
    configure_logging(stream=sys.stdout, level="INFO")


def configure_logging_for_mcp_stdio() -> None:
    """MCP stdio 서버용 — 로그는 반드시 stderr 로 보낸다.

    MCP 서버는 stdin/stdout 으로 JSON-RPC 메시지를 주고받는다. 만약 logger 가
    stdout 에 한 줄이라도 쓰면 클라이언트(Claude Code 등) 가 그것을 JSON-RPC
    응답으로 오해해 프로토콜 자체가 깨진다.

    stderr 는 별도 채널이라 클라이언트가 디버그 표시용으로만 사용한다 (파싱
    안 함). 그래서 안전하다.

    자세한 배경: docs/guides/asyncio-event-loop-and-resources.md
    """
    configure_logging(stream=sys.stderr, level="INFO")
