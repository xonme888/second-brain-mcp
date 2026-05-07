"""MCP Facade 진입점 — Claude Code 가 stdio 로 붙는 MCP 서버.

Claude Code 등록:
    claude mcp add second-brain -- uv --directory \\
        /Users/me/project/case-study/test/apps/second_brain run \\
        python -m second_brain.main_mcp_facade

Capture / Recall A2A 서버가 별도 프로세스로 기동 중이어야 한다 (8003/8004).

설계 노트
========
- **stdio 보호**: 로그는 반드시 stderr 로. stdout 은 MCP JSON-RPC 채널이라
  로그 한 줄도 섞이면 안 된다. `configure_logging_for_mcp_stdio()` 사용.
- **이벤트 루프 격리**: FastMCP 의 lifespan 안에서만 async 자원(httpx 클라이언트,
  bridge 디스커버리) 을 만들고 정리. `asyncio.run()` 따로 호출하지 않음 —
  mcp.run() 이 한 번 만든 루프 안에서 모든 작업이 일어나야 자원이 안 깨진다.
  자세한 배경: docs/guides/asyncio-event-loop-and-resources.md
- **타입 명시 tool**: 각 tool 마다 별도 함수로 시그니처를 명시. Claude Code
  의 LLM 이 자연어를 정확한 tool 인자로 매핑하기 위함.
- **sensitivity 강제 public**: A2AToMcpBridge 가 force_public_sensitivity=True
  로 설정되어, Claude Code 입력에 어떤 sensitivity 가 들어와도 public 으로
  덮어쓴다 (Anthropic 클라우드 경유 보호). private 캡처는 별도 CLI (`sb`) 로.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncIterator

import httpx
from mcp.server.fastmcp import FastMCP

from second_brain.observability_setup import configure_logging_for_mcp_stdio
from second_brain.presentation.mcp_facade import (
    FacadeSettings,
    build_capture_bridge,
    build_recall_bridge,
)
from shared.infra_mcp_facade import A2AToMcpBridge
from shared.observability import bind_context, get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# 모듈 전역 상태 — lifespan 으로 채워진다
# ---------------------------------------------------------------------------


@dataclass
class _BridgeState:
    """디스커버리된 두 브릿지와 공유 http 클라이언트.

    tool 함수들이 모듈 전역 _state 를 통해 접근한다 — FastMCP 의 Context 를
    인자로 받는 방식보다 단순하고, 본 facade 는 단일 인스턴스라 안전하다.
    """

    capture: A2AToMcpBridge | None = None
    recall: A2AToMcpBridge | None = None
    http: httpx.AsyncClient | None = None


_state = _BridgeState()


# ---------------------------------------------------------------------------
# Lifespan — mcp.run() 의 이벤트 루프 안에서 한 번만 실행됨
# ---------------------------------------------------------------------------


@asynccontextmanager
async def _lifespan(server: FastMCP) -> AsyncIterator[None]:
    """MCP 서버 시작 시 두 A2A 에이전트 디스커버리, 종료 시 자원 정리.

    이 함수의 모든 await 는 mcp.run() 이 만든 단일 이벤트 루프 안에서 실행
    되므로, 여기서 만든 httpx.AsyncClient 의 connection pool 이 같은 루프에
    안전하게 묶인다. 이후 모든 tool 호출도 같은 루프이므로 재사용 가능.

    A2A 에이전트가 미기동이거나 디스커버리 실패 시 lifespan 시작에서 예외가
    나며, MCP 서버 자체가 뜨지 않는다 — Claude Code 에 명확한 오류 신호.
    """
    settings = FacadeSettings()
    log.info(
        "MCP Facade 시작",
        capture_url=settings.capture_url,
        recall_url=settings.recall_url,
    )

    _state.http = httpx.AsyncClient(timeout=30.0)
    _state.capture = build_capture_bridge(settings=settings, http_client=_state.http)
    _state.recall = build_recall_bridge(settings=settings, http_client=_state.http)

    try:
        await _state.capture.discover()
        log.info(
            "capture 에이전트 디스커버리 완료",
            skills=_state.capture.discovered_skill_ids(),
        )
        await _state.recall.discover()
        log.info(
            "recall 에이전트 디스커버리 완료",
            skills=_state.recall.discovered_skill_ids(),
        )
    except Exception as exc:
        log.error("디스커버리 실패 — A2A 서버가 기동 중인지 확인하세요", error=str(exc))
        await _state.http.aclose()
        raise

    try:
        yield
    finally:
        log.info("MCP Facade 종료")
        if _state.http is not None:
            await _state.http.aclose()
        _state.capture = None
        _state.recall = None
        _state.http = None


# ---------------------------------------------------------------------------
# FastMCP 인스턴스
# ---------------------------------------------------------------------------

mcp = FastMCP("second-brain", lifespan=_lifespan)


# ---------------------------------------------------------------------------
# 5개 MCP tool — 각각 타입 명시된 별도 함수
# ---------------------------------------------------------------------------


@mcp.tool()
async def capture_text(text: str) -> dict:
    """텍스트(메모, 자료, 생각 정리 등) 한 건을 세컨드 브레인에 캡처한다.

    분류, 임베딩, 기존 지식과의 자동 연결, 7일 뒤 복습 일정 등록까지 한 번에
    처리된다. 사용자가 "이 메모 캡처해줘", "이거 정리해서 저장해줘" 같이
    자연어로 호출할 때 사용.

    민감 콘텐츠(일기, QT 등) 는 이 tool 로 보내면 안 된다 — Claude Code 는
    Anthropic 클라우드를 거치므로 이미 외부에 노출됨. 민감 콘텐츠는 로컬
    CLI `sb capture-private` 로 별도 입력해야 한다.
    """
    bind_context(tool="capture_text")
    assert _state.capture is not None, "lifespan 미시작 상태에서 tool 호출됨"
    return await _state.capture.invoke_tool(
        tool_name="capture",
        arguments={"source_kind": "markdown", "raw_payload": {"text": text}},
    )


@mcp.tool()
async def capture_url(url: str) -> dict:
    """웹 URL 한 건을 받아 본문을 자동 추출하고 세컨드 브레인에 캡처한다.

    trafilatura 가 광고/네비 제거하고 메인 콘텐츠만 추출한다. 사용자가
    "이 URL 정리해줘", "이 글 저장해줘" 같이 호출할 때 사용.
    """
    bind_context(tool="capture_url")
    assert _state.capture is not None, "lifespan 미시작 상태에서 tool 호출됨"
    return await _state.capture.invoke_tool(
        tool_name="capture",
        arguments={"source_kind": "web", "raw_payload": {"url": url}},
    )


@mcp.tool()
async def capture_youtube(url: str) -> dict:
    """유튜브 URL 한 건을 받아 자막을 추출하고 세컨드 브레인에 캡처한다.

    yt-dlp 가 한국어 → 영어 순으로 자막을 시도하며, 자동 생성 자막도 fallback
    으로 받는다. 사용자가 "이 영상 캡처해줘", "이 영상 요약해서 저장" 같이
    호출할 때 사용.
    """
    bind_context(tool="capture_youtube")
    assert _state.capture is not None, "lifespan 미시작 상태에서 tool 호출됨"
    return await _state.capture.invoke_tool(
        tool_name="capture",
        arguments={"source_kind": "youtube", "raw_payload": {"url": url}},
    )


@mcp.tool()
async def recall_today(limit: int = 20) -> dict:
    """오늘 due 가 도달한 회상 카드 목록을 돌려준다.

    SM-2 알고리즘으로 등록된 카드 중 due_at <= now 인 카드들. 각 항목에
    card_id, title, summary, due_at 이 들어 있어 사용자가 골라 답변할 수 있다.
    "오늘 회상할 거 보여줘" 같이 호출.
    """
    bind_context(tool="recall_today")
    assert _state.recall is not None, "lifespan 미시작 상태에서 tool 호출됨"
    return await _state.recall.invoke_tool(
        tool_name="today",
        arguments={"limit": limit},
    )


@mcp.tool()
async def submit_recall_answer(card_id: str, answer: str) -> dict:
    """회상 카드 한 장에 대한 사용자 답변을 평가하고 SM-2 일정을 갱신한다.

    평가 결과(correct/partial/wrong) 에 따라 다음 due_at, ease_factor,
    interval_days 가 자동 계산되어 응답에 들어간다.
    """
    bind_context(tool="submit_recall_answer")
    assert _state.recall is not None, "lifespan 미시작 상태에서 tool 호출됨"
    return await _state.recall.invoke_tool(
        tool_name="submit_answer",
        arguments={"card_id": card_id, "answer": answer},
    )


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------


def main() -> None:
    """stdio 로 MCP 서버를 띄운다 — Claude Code 가 stdin/stdout 으로 붙는다.

    로그는 반드시 stderr 로 (configure_logging_for_mcp_stdio). lifespan 안에서
    httpx 클라이언트 + 두 브릿지 디스커버리 + 정리가 모두 일어난다.
    """
    configure_logging_for_mcp_stdio()
    mcp.run()


if __name__ == "__main__":
    main()
