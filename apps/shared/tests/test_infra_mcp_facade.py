"""MCP Facade 엔진(A2AToMcpBridge) 의 동작 계약 검증.

핵심 검증:
- AgentCard 디스커버리 → skill 자동 등록
- tool 호출 → A2A message/send 변환 → 응답 dict 반환
- A2A 에러 → MCP 친화적 에러 매핑
- 입력 sensitivity 강제 public (Claude Code 경유 시 안전 정책)
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from shared.infra_a2a import (
    AgentCard,
    AgentSkill,
    SkillRequest,
    SkillResult,
    create_a2a_app,
)
from shared.infra_mcp_facade import (
    A2AToMcpBridge,
    A2ABridgeError,
    BridgeSettings,
)


# ---------------------------------------------------------------------------
# 가짜 A2A 에이전트 (FastAPI TestClient 기반) — 브릿지 대상
# ---------------------------------------------------------------------------


async def _capture_skill(req: SkillRequest) -> SkillResult:
    """capture skill 가짜 — 받은 데이터를 그대로 응답에 포함."""
    return SkillResult(
        data={
            "captured_text": req.arguments.get("text", ""),
            "sensitivity_received": req.arguments.get("sensitivity", "unknown"),
        }
    )


async def _explode_skill(req: SkillRequest) -> SkillResult:
    """의도적 실패."""
    raise RuntimeError("터졌습니다")


def _가짜_AgentCard() -> AgentCard:
    return AgentCard(
        name="capture-orchestrator",
        description="가짜 캡처 오케스트레이터",
        version="0.1.0",
        url="http://test/",
        skills=[
            AgentSkill(
                id="capture",
                name="캡처",
                description="텍스트를 받아 캡처한다",
            ),
            AgentSkill(
                id="explode",
                name="폭발",
                description="실패 테스트",
            ),
        ],
    )


@pytest.fixture
def 가짜_a2a_클라이언트() -> TestClient:
    """A2A 에이전트를 FastAPI TestClient 로 띄운다."""
    app = create_a2a_app(
        agent_card=_가짜_AgentCard(),
        skill_handlers={"capture": _capture_skill, "explode": _explode_skill},
    )
    return TestClient(app)


# ---------------------------------------------------------------------------
# 디스커버리
# ---------------------------------------------------------------------------


class Test_AgentCard_디스커버리:
    """브릿지가 시작 시 AgentCard 를 가져와 캐싱한다."""

    async def test_skills_목록을_불러온다(
        self, 가짜_a2a_클라이언트: TestClient
    ) -> None:
        # Given
        bridge = A2AToMcpBridge(
            settings=BridgeSettings(agent_url="http://test/"),
            http_client=가짜_a2a_클라이언트,
        )

        # When
        await bridge.discover()

        # Then
        skill_ids = bridge.discovered_skill_ids()
        assert {"capture", "explode"} == set(skill_ids)


# ---------------------------------------------------------------------------
# tool 호출 → message/send 변환
# ---------------------------------------------------------------------------


class Test_tool_호출_변환:
    """invoke_tool 이 A2A message/send 를 호출하고 결과를 dict 로 변환한다."""

    async def test_정상_호출의_data_변환(
        self, 가짜_a2a_클라이언트: TestClient
    ) -> None:
        # Given
        bridge = A2AToMcpBridge(
            settings=BridgeSettings(agent_url="http://test/"),
            http_client=가짜_a2a_클라이언트,
        )
        await bridge.discover()

        # When — capture skill 을 부르되 sensitivity 인자는 일부러 빼본다
        result = await bridge.invoke_tool(
            tool_name="capture", arguments={"text": "안녕하세요"}
        )

        # Then
        assert result["captured_text"] == "안녕하세요"

    async def test_핸들러_실패는_A2ABridgeError(
        self, 가짜_a2a_클라이언트: TestClient
    ) -> None:
        bridge = A2AToMcpBridge(
            settings=BridgeSettings(agent_url="http://test/"),
            http_client=가짜_a2a_클라이언트,
        )
        await bridge.discover()

        with pytest.raises(A2ABridgeError) as exc_info:
            await bridge.invoke_tool(tool_name="explode", arguments={})
        assert "터졌습니다" in str(exc_info.value) or "failed" in str(
            exc_info.value
        ).lower()

    async def test_없는_tool은_A2ABridgeError(
        self, 가짜_a2a_클라이언트: TestClient
    ) -> None:
        bridge = A2AToMcpBridge(
            settings=BridgeSettings(agent_url="http://test/"),
            http_client=가짜_a2a_클라이언트,
        )
        await bridge.discover()

        with pytest.raises(A2ABridgeError):
            await bridge.invoke_tool(tool_name="없는_tool", arguments={})


# ---------------------------------------------------------------------------
# sensitivity 강제 public — Claude Code 경유 시 핵심 안전 정책
# ---------------------------------------------------------------------------


class Test_입력_sensitivity_강제_public:
    """force_public_sensitivity 모드면 어떤 sensitivity 인자가 들어와도 public 으로 덮어쓴다."""

    async def test_private_인자가_들어와도_public으로_변환(
        self, 가짜_a2a_클라이언트: TestClient
    ) -> None:
        # Given — 강제 public 모드
        bridge = A2AToMcpBridge(
            settings=BridgeSettings(
                agent_url="http://test/", force_public_sensitivity=True
            ),
            http_client=가짜_a2a_클라이언트,
        )
        await bridge.discover()

        # When — sensitivity=private 인자 강제 시도
        result = await bridge.invoke_tool(
            tool_name="capture",
            arguments={"text": "민감 시도", "sensitivity": "private"},
        )

        # Then — 가짜 핸들러가 받은 sensitivity 가 public 으로 덮어써진 게 보임
        assert result["sensitivity_received"] == "public"

    async def test_force_public_없으면_원본_sensitivity_유지(
        self, 가짜_a2a_클라이언트: TestClient
    ) -> None:
        bridge = A2AToMcpBridge(
            settings=BridgeSettings(
                agent_url="http://test/", force_public_sensitivity=False
            ),
            http_client=가짜_a2a_클라이언트,
        )
        await bridge.discover()

        result = await bridge.invoke_tool(
            tool_name="capture",
            arguments={"text": "그대로", "sensitivity": "private"},
        )
        assert result["sensitivity_received"] == "private"
