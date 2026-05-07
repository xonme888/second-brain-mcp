"""BridgeSettings — A2AToMcpBridge 의 동작 옵션.

도메인별 facade 가 자기 인스턴스를 만들 때 이 Settings 를 채워서 주입한다.
환경변수 자동 로딩은 도메인 facade 단계에서 자기 접두사로 다시 감싼다 —
여기서는 일반 데이터 클래스로 둔다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BridgeSettings:
    """브릿지 한 인스턴스의 동작 옵션.

    agent_url: 대상 A2A 에이전트의 베이스 URL (트레일링 슬래시 포함 권장).
    force_public_sensitivity: True 면 invoke_tool 의 arguments 에 들어온
      sensitivity 키를 무조건 "public" 으로 덮어쓴다 — Claude Code 같은
      외부 클라이언트 경유 시 민감 콘텐츠가 새지 않게 막는 안전 게이트.
    request_timeout_seconds: 단일 A2A 호출의 최대 대기 시간.
    """

    agent_url: str
    force_public_sensitivity: bool = True
    request_timeout_seconds: float = 30.0
