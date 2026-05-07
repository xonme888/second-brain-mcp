"""Recall Orchestrator A2A 서버 진입점.

skills:
- today — 오늘 회상할 카드 목록 반환
- submit_answer — 사용자 답변 받아 평가·갱신
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI

from second_brain.domain.recall_service import RecallOrchestratorService
from shared.domain.values import CardId
from shared.infra_a2a import (
    AgentCard,
    AgentSkill,
    SkillRequest,
    SkillResult,
    create_a2a_app,
)


RECALL_AGENT_CARD = AgentCard(
    name="recall-orchestrator",
    description=(
        "세컨드 브레인의 회상 모드 오케스트레이터. 오늘 due 인 카드를 출제하고 "
        "사용자 답변을 평가해 SM-2 일정을 갱신한다."
    ),
    version="0.1.0",
    url="http://localhost:8004/",
    skills=[
        AgentSkill(
            id="today",
            name="오늘 회상",
            description="오늘 회상할 카드 목록을 돌려준다.",
            tags=["recall", "list"],
            examples=['{"skill": "today", "limit": 5}'],
        ),
        AgentSkill(
            id="submit_answer",
            name="답변 제출",
            description="카드에 대한 사용자 답변을 평가하고 다음 일정을 잡는다.",
            tags=["recall", "evaluate"],
            examples=[
                '{"skill": "submit_answer", "card_id": "c-abc", "answer": "..."}'
            ],
        ),
    ],
)


def create_recall_orchestrator_app(
    *, service: RecallOrchestratorService
) -> FastAPI:
    """RecallOrchestratorService 를 A2A 서버로 노출하는 FastAPI 앱 팩토리."""

    async def handle_today(req: SkillRequest) -> SkillResult:
        """오늘 due 인 카드 목록을 돌려준다."""
        limit = int(req.arguments.get("limit", 20))
        items = await service.today(now=datetime.now(timezone.utc), limit=limit)
        return SkillResult(
            data={
                "items": [
                    {
                        "card_id": it.card.id,
                        "title": it.card.title,
                        "summary": it.card.summary,
                        "due_at": it.schedule.due_at.isoformat(),
                    }
                    for it in items
                ],
                "count": len(items),
            }
        )

    async def handle_submit_answer(req: SkillRequest) -> SkillResult:
        """카드 한 장에 대한 답변을 평가하고 다음 일정을 갱신한다."""
        card_id_raw = req.arguments.get("card_id")
        answer = req.arguments.get("answer")
        if not card_id_raw or not isinstance(answer, str):
            raise ValueError("card_id 와 answer 가 모두 필요합니다")
        outcome = await service.submit_answer(
            card_id=CardId(card_id_raw),
            answer=answer,
            now=datetime.now(timezone.utc),
        )
        return SkillResult(
            data={
                "card_id": outcome.card_id,
                "verdict": outcome.verdict,
                "rationale": outcome.rationale,
                "next_due_at": outcome.new_schedule.due_at.isoformat(),
                "interval_days": outcome.new_schedule.interval_days,
                "ease_factor": outcome.new_schedule.ease_factor,
            }
        )

    return create_a2a_app(
        agent_card=RECALL_AGENT_CARD,
        skill_handlers={
            "today": handle_today,
            "submit_answer": handle_submit_answer,
        },
    )
