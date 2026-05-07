"""Capture Orchestrator A2A 서버 진입점.

CaptureOrchestratorService 도메인 서비스를 A2A skill 로 노출한다. shared.infra_a2a
의 create_a2a_app 팩토리 한 함수로 FastAPI 앱이 만들어진다 — 직접 손코딩하는
부분은 AgentCard 와 skill 핸들러 두 가지뿐.

사용 패턴:
    service = CaptureOrchestratorService(...)
    app = create_capture_orchestrator_app(service=service)
    # uvicorn.run(app, host="127.0.0.1", port=8003)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI

from second_brain.domain.capture_service import (
    CaptureOrchestratorService,
    CaptureRequest,
)
from second_brain.domain.entities import SourceKind
from shared.domain.values import Sensitivity
from shared.infra_a2a import (
    AgentCard,
    AgentSkill,
    SkillRequest,
    SkillResult,
    create_a2a_app,
)


CAPTURE_AGENT_CARD = AgentCard(
    name="capture-orchestrator",
    description=(
        "세컨드 브레인의 캡처 흐름 오케스트레이터. 입력 자료를 받아 7단계로 "
        "정규화·분류·임베딩·검색·요약·그래프·일정 영속까지 처리한다."
    ),
    version="0.1.0",
    url="http://localhost:8003/",
    skills=[
        AgentSkill(
            id="capture",
            name="자료 캡처",
            description=(
                "텍스트(또는 URL/유튜브) 한 건을 받아 지식 그래프에 노드를 만들고 "
                "기존 지식과의 연결을 찾아 카드를 생성, 7일 뒤 회상 일정에 등록한다."
            ),
            tags=["capture", "knowledge", "graph"],
            examples=[
                '{"skill": "capture", "source_kind": "markdown", '
                '"raw_payload": {"text": "확증편향에 대한 메모"}}',
                '{"skill": "capture", "source_kind": "markdown", '
                '"raw_payload": {"text": "오늘의 묵상"}, "sensitivity": "private"}',
            ],
        ),
    ],
)
"""capture-orchestrator 의 AgentCard.

본 단계는 capture skill 한 개만 노출한다. recall 흐름은 별도 오케스트레이터
(recall-orchestrator) 가 담당하며 별도 A2A 서버로 분리된다 (TRD §7.1).
"""


def _arguments_검증_및_변환(
    arguments: dict[str, Any],
) -> CaptureRequest:
    """skill arguments dict 를 도메인 CaptureRequest 로 변환한다.

    필수 필드 (source_kind, raw_payload) 가 없으면 ValueError 로 일찍 막는다.
    sensitivity 가 잘못된 값이면 마찬가지로 실패시켜 잘못된 도메인 상태가
    들어가지 않게 한다.
    """
    raw_kind = arguments.get("source_kind")
    if raw_kind is None:
        raise ValueError("source_kind 필드가 필요합니다")
    try:
        kind = SourceKind(raw_kind)
    except ValueError as exc:
        raise ValueError(
            f"알 수 없는 source_kind: {raw_kind}. "
            f"허용: {[k.value for k in SourceKind]}"
        ) from exc

    raw_payload = arguments.get("raw_payload")
    if not isinstance(raw_payload, dict):
        raise ValueError("raw_payload 는 dict 여야 합니다")

    sensitivity_raw = arguments.get("sensitivity", "public")
    if sensitivity_raw not in ("public", "private"):
        raise ValueError(
            f"sensitivity 는 public/private 중 하나여야 합니다 (받은 값: {sensitivity_raw})"
        )
    sensitivity: Sensitivity = sensitivity_raw  # type: ignore[assignment]

    return CaptureRequest(
        source_kind=kind,
        raw_payload=raw_payload,
        declared_sensitivity=sensitivity,
    )


def create_capture_orchestrator_app(
    *, service: CaptureOrchestratorService
) -> FastAPI:
    """주입된 CaptureOrchestratorService 를 A2A 서버로 래핑한 FastAPI 앱을 만든다.

    A2A 의 모든 boilerplate (AgentCard 디스커버리, JSON-RPC 디스패처, Task 저장)
    는 shared.infra_a2a 가 제공하므로 여기서는 capture skill 핸들러 한 개만
    구현하면 된다.
    """

    async def handle_capture(req: SkillRequest) -> SkillResult:
        """capture skill 호출을 도메인 CaptureRequest 로 변환해 서비스에 위임."""
        capture_req = _arguments_검증_및_변환(req.arguments)
        result = await service.capture(
            request=capture_req, now=datetime.now(timezone.utc)
        )
        # 도메인 결과를 dict 로 직렬화해 응답
        return SkillResult(
            data={
                "node_id": result.node_id,
                "card_id": result.card_id,
                "schedule_id": result.schedule_id,
                "edges_created": result.edges_created,
                "similar_nodes_found": result.similar_nodes_found,
                "session_status": result.session.status.value,
            }
        )

    return create_a2a_app(
        agent_card=CAPTURE_AGENT_CARD,
        skill_handlers={"capture": handle_capture},
    )
