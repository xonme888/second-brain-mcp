"""infra_a2a — A2A 서버 표준 boilerplate.

lv4/lv5 학습 단계에서 손으로 짠 A2A 서버 패턴을 일반화한 모듈. 도메인 패키지
가 자기 에이전트를 만들 때는 create_a2a_app(agent_card, skill_handlers) 한
줄로 FastAPI 앱을 얻을 수 있다 — JSON-RPC 디스패처, AgentCard 디스커버리
엔드포인트, Task 인메모리 저장소, skill 추출, 에러 매핑이 모두 자동으로
세팅된다.
"""

from shared.infra_a2a.app import create_a2a_app
from shared.infra_a2a.models import (
    AgentCard,
    AgentSkill,
    SkillHandler,
    SkillRequest,
    SkillResult,
)

__all__ = [
    "AgentCard",
    "AgentSkill",
    "SkillHandler",
    "SkillRequest",
    "SkillResult",
    "create_a2a_app",
]
