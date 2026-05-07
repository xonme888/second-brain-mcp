"""A2A 서버에서 사용하는 데이터 모델과 핸들러 시그니처.

A2A 표준 명세의 핵심 개념(AgentCard, Skill, Message, Task) 을 본 프로젝트에
필요한 최소 형태로 모델링했다. 표준 전체를 따르지 않고 학습/포트폴리오에
필요한 부분만 가져온다 — 누락 필드는 후속 단계에서 추가 가능하다.

dataclass 가 아니라 pydantic BaseModel 을 쓰는 이유: AgentCard 는 외부에
HTTP JSON 으로 노출되므로 직렬화·역직렬화 일관성이 중요하다. Settings 와
같은 결로 pydantic v2 의 model_config 컨벤션을 사용한다.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from pydantic import BaseModel, Field


class AgentSkill(BaseModel):
    """A2A AgentCard 의 한 skill 항목.

    id 는 호출 시 지정되는 문자열, name/description 은 사람이 읽는 메타.
    examples 는 자연어 호출자(LLM 등) 에게 사용 패턴을 알려주는 짧은 예시.
    """

    id: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    input_modes: list[str] = Field(default_factory=lambda: ["application/json"])
    examples: list[str] = Field(default_factory=list)


class AgentCard(BaseModel):
    """A2A 에이전트의 자기 광고 메타 — `/.well-known/agent-card.json` 에 노출.

    A2A 표준의 AgentCard 의 본질적 필드만 모델링한다. 디스커버리/매칭에 충분
    하며, 호환 클라이언트(다른 에이전트 / MCP Facade) 가 이 카드만 보고 호출
    경로를 결정할 수 있다.
    """

    name: str
    description: str
    version: str
    url: str
    protocol_version: str = "0.3.0"
    capabilities: dict[str, bool] = Field(
        default_factory=lambda: {"streaming": False, "pushNotifications": False}
    )
    default_input_modes: list[str] = Field(default_factory=lambda: ["application/json"])
    default_output_modes: list[str] = Field(
        default_factory=lambda: ["application/json"]
    )
    skills: list[AgentSkill]


class SkillRequest(BaseModel):
    """skill 핸들러에 전달되는 입력 컨테이너.

    JSON-RPC params 의 message 에서 추출된 인자 dict 를 그대로 가지고 있다.
    핸들러는 arguments 딕셔너리에서 자기에게 필요한 키를 꺼내 쓴다.

    task_id, context_id 는 핸들러가 로그/추적에 사용할 수 있도록 함께 전달된다.
    """

    skill_id: str
    arguments: dict[str, Any]
    task_id: str
    context_id: str


class SkillResult(BaseModel):
    """skill 핸들러가 반환하는 결과 컨테이너.

    data 는 응답 메시지의 DataPart 본문이 된다. text 가 채워지면 사람이 읽는
    응답 메시지로도 같이 표현된다 (선택).
    """

    data: dict[str, Any] = Field(default_factory=dict)
    text: str | None = None


# 핸들러 시그니처 — async 함수 한 개로 한 skill 을 처리한다
SkillHandler = Callable[[SkillRequest], Awaitable[SkillResult]]
