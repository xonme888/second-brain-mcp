"""infra_mcp_facade — A2A 에이전트를 MCP tool 로 래핑하는 브릿지 엔진.

Claude Code 같은 MCP 전용 클라이언트가 A2A 오케스트레이터를 자연어로 호출
가능하게 한다. 이 패키지는 generic 한 엔진만 제공하고, 도메인별 facade 인스턴스
구성은 도메인 패키지(apps/second_brain/presentation/mcp_facade.py 등) 가 한다.

핵심 책임:
- AgentCard 디스커버리 (시작 시 1회)
- skill → MCP tool 자동 등록
- tool 호출 → A2A `message/send` 변환
- A2A JSON-RPC 에러 → MCP 친화적 에러 변환
- (선택) 입력 sensitivity 를 public 으로 강제 — Claude Code 경유 시 안전 정책

본 단계에서는 엔진과 단위 테스트만. 실제 MCP/Claude Code 등록은 도메인
패키지의 facade 진입점에서 FastMCP 와 결합한다.
"""

from shared.infra_mcp_facade.bridge import A2ABridgeError, A2AToMcpBridge
from shared.infra_mcp_facade.settings import BridgeSettings

__all__ = [
    "A2ABridgeError",
    "A2AToMcpBridge",
    "BridgeSettings",
]
