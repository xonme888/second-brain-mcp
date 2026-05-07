"""MCP Facade — Claude Code 같은 MCP 클라이언트가 Second Brain 을 자연어로 호출하게 하는 진입점.

도메인의 capture-orchestrator(A2A :8003) 와 recall-orchestrator(A2A :8004) 를
MCP tool 로 노출한다. 각 A2A 에이전트마다 A2AToMcpBridge 인스턴스 한 개를
만들어 AgentCard 디스커버리 → MCP tool 자동 등록 → tool 호출 → A2A 변환 까지
처리한다.

설계:
- 엔진(브릿지) 은 shared.infra_mcp_facade 가 제공. 여기서는 도메인의 두 A2A
  에이전트에 대한 thin glue 만 담는다.
- Claude Code 입력은 sensitivity=public 강제 (BridgeSettings.force_public_sensitivity).
  private 콘텐츠는 별도 CLI 로만 들어와야 한다.
- FastMCP 등록은 register_tools_on_mcp() 함수가 담당 — 실제 진입점에서 한 번
  호출해 주면 된다.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from shared.infra_mcp_facade import (
    A2ABridgeError,
    A2AToMcpBridge,
    BridgeSettings,
)
from shared.settings import BaseAppSettings


class FacadeSettings(BaseAppSettings):
    """MCP Facade 가 가리킬 두 A2A 에이전트의 URL.

    환경변수:
    - SECONDBRAIN_FACADE_CAPTURE_URL — capture-orchestrator 의 베이스 URL
    - SECONDBRAIN_FACADE_RECALL_URL — recall-orchestrator 의 베이스 URL
    - SECONDBRAIN_FACADE_FORCE_PUBLIC — public 강제 여부 (기본 True)
    """

    capture_url: str = "http://127.0.0.1:8003/"
    recall_url: str = "http://127.0.0.1:8004/"
    force_public: bool = True

    model_config = BaseAppSettings.model_config_with_prefix("SECONDBRAIN_FACADE_")


def build_capture_bridge(
    *,
    settings: FacadeSettings,
    http_client: Any,
) -> A2AToMcpBridge:
    """capture-orchestrator 용 브릿지를 만든다 (디스커버리는 별도 호출 필요).

    http_client 는 FastAPI TestClient (테스트) 또는 httpx.AsyncClient (운영) 등.
    """
    return A2AToMcpBridge(
        settings=BridgeSettings(
            agent_url=settings.capture_url,
            force_public_sensitivity=settings.force_public,
        ),
        http_client=http_client,
    )


def build_recall_bridge(
    *,
    settings: FacadeSettings,
    http_client: Any,
) -> A2AToMcpBridge:
    """recall-orchestrator 용 브릿지를 만든다.

    recall 흐름은 본인이 카드에 답하는 단계라 sensitivity 게이트가 입력에는
    적용되지 않지만, 일관성을 위해 같은 force_public 옵션을 따른다.
    """
    return A2AToMcpBridge(
        settings=BridgeSettings(
            agent_url=settings.recall_url,
            force_public_sensitivity=settings.force_public,
        ),
        http_client=http_client,
    )


# 도메인이 노출하고 싶은 5개 MCP tool 의 메타. FastMCP 등록 단계에서 사용한다.
# 각 tool 은 어떤 bridge 의 어떤 skill 로 매핑되는지를 함께 갖는다.
TOOL_SPECS: list[dict[str, str]] = [
    {
        "tool_name": "capture_text",
        "bridge": "capture",
        "skill": "capture",
        "source_kind": "markdown",
        "description": (
            "사용자가 입력한 마크다운 텍스트(메모, 자료 등) 를 세컨드 브레인에 캡처한다. "
            "분류·임베딩·연결·복습 일정 등록까지 자동으로 처리된다."
        ),
    },
    {
        "tool_name": "capture_url",
        "bridge": "capture",
        "skill": "capture",
        "source_kind": "web",
        "description": (
            "웹 URL 을 받아 본문을 추출하고 세컨드 브레인에 캡처한다. (web 어댑터 활성 필요)"
        ),
    },
    {
        "tool_name": "capture_youtube",
        "bridge": "capture",
        "skill": "capture",
        "source_kind": "youtube",
        "description": (
            "유튜브 URL 을 받아 자막을 추출하고 세컨드 브레인에 캡처한다. (youtube 어댑터 활성 필요)"
        ),
    },
    {
        "tool_name": "recall_today",
        "bridge": "recall",
        "skill": "today",
        "description": "오늘 회상할 카드 목록을 돌려준다.",
    },
    {
        "tool_name": "submit_recall_answer",
        "bridge": "recall",
        "skill": "submit_answer",
        "description": (
            "회상 모드에서 카드에 대한 사용자 답변을 제출한다. 평가 결과로 다음 복습 일정이 갱신된다."
        ),
    },
]


def make_tool_invoker(
    *,
    capture_bridge: A2AToMcpBridge,
    recall_bridge: A2AToMcpBridge,
) -> Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]:
    """MCP tool 호출을 받아 적절한 브릿지로 디스패치하는 함수를 만든다.

    이 함수는 (tool_name, arguments) 만 받아 결과 dict 를 돌려준다 — FastMCP
    의 tool 등록 함수에 그대로 연결할 수 있는 시그니처다. 진입점에서 FastMCP
    의 @mcp.tool 데코레이터로 각 tool_name 마다 한 줄로 등록하면 된다.
    """

    spec_by_name = {s["tool_name"]: s for s in TOOL_SPECS}

    async def invoke(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        spec = spec_by_name.get(tool_name)
        if spec is None:
            raise A2ABridgeError(f"등록되지 않은 facade tool: {tool_name}")

        bridge = capture_bridge if spec["bridge"] == "capture" else recall_bridge

        # capture_* tool 은 source_kind 와 raw_payload 를 자동으로 채워 넣는다 —
        # Claude Code 는 자연어 인자(text/url 등) 만 주고, 도메인 형식 변환은
        # facade 가 책임진다.
        if spec["bridge"] == "capture":
            kind = spec["source_kind"]
            if kind == "markdown":
                payload = {"text": arguments.get("text", "")}
            elif kind == "web":
                payload = {"url": arguments.get("url", "")}
            elif kind == "youtube":
                payload = {"url": arguments.get("url", "")}
            else:
                payload = {}

            return await bridge.invoke_tool(
                tool_name=spec["skill"],
                arguments={
                    "source_kind": kind,
                    "raw_payload": payload,
                },
            )

        # recall_* tool 은 인자를 그대로 전달
        return await bridge.invoke_tool(
            tool_name=spec["skill"], arguments=arguments
        )

    return invoke
