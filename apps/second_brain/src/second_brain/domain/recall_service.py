"""RecallOrchestratorService — 회상 한 사이클의 도메인 서비스.

회상 모드 흐름:
1. today() — srs.list_due 로 오늘 due 카드 목록을 돌려준다.
2. submit_answer(card_id, answer) — recall-agent 의 evaluate 호출,
   결과를 srs.record_evaluation 으로 갱신.

ask (출제) 단계는 호출자가 별도로 recall-agent.ask 를 부를 수도 있지만,
기본 흐름은 today() 로 받은 카드의 본문을 그대로 보여주고 사용자 답변을
받는 형태로 본다 — 출제 LLM 호출은 후속 강화 옵션.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Awaitable, Callable, Literal

from second_brain.domain.entities import Card, ReviewSchedule
from second_brain.domain.ports import CardRepositoryPort, SrsSchedulerPort
from shared.domain.values import CardId

Verdict = Literal["correct", "partial", "wrong"]


# 외부 평가 함수 시그니처 — recall-agent A2A 클라이언트 또는 인메모리 더미 모두
# 이 시그니처를 만족시키면 도메인 서비스가 똑같이 호출할 수 있다
EvaluatorCallable = Callable[[Card, str], Awaitable[tuple[Verdict, str]]]


@dataclass(frozen=True, slots=True)
class DueItem:
    """today() 로 돌려주는 한 항목 — 카드와 일정 메타를 함께."""

    card: Card
    schedule: ReviewSchedule


@dataclass(frozen=True, slots=True)
class EvaluationOutcome:
    """submit_answer 의 결과."""

    card_id: CardId
    verdict: Verdict
    rationale: str
    new_schedule: ReviewSchedule


class RecallOrchestratorService:
    """회상 모드 한 사이클을 어댑터 위임으로 실행하는 도메인 서비스.

    evaluator 는 외부 함수로 주입받는다 — 테스트에서는 결정적 더미 함수,
    운영에서는 recall-agent A2A 호출로 갈아끼울 수 있다.
    """

    def __init__(
        self,
        *,
        cards: CardRepositoryPort,
        srs: SrsSchedulerPort,
        evaluator: EvaluatorCallable,
    ) -> None:
        """카드 저장소, SRS 일정, 평가 함수를 주입받는다."""
        self._cards = cards
        self._srs = srs
        self._evaluator = evaluator

    async def today(
        self, *, now: datetime, limit: int = 20
    ) -> list[DueItem]:
        """now 시점에 due 가 도달한 카드들의 (Card, ReviewSchedule) 목록을 돌려준다.

        SRS 일정에서 due 인 카드를 가져온 뒤 카드 저장소로 본문을 합쳐 준다.
        카드가 없으면 일정만 있는 어색한 상태이므로 그 일정은 건너뛴다.
        """
        due = await self._srs.list_due(now=now, limit=limit)
        items: list[DueItem] = []
        for sched in due:
            card = await self._cards.get(card_id=sched.card_id)
            if card is None:
                continue
            items.append(DueItem(card=card, schedule=sched))
        return items

    async def submit_answer(
        self,
        *,
        card_id: CardId,
        answer: str,
        now: datetime,
    ) -> EvaluationOutcome:
        """사용자 답변을 받아 평가하고 SRS 를 갱신한다.

        evaluator 가 (verdict, rationale) 을 돌려주면, srs.record_evaluation 이
        SM-2 갱신을 적용해 새 ReviewSchedule 을 반환한다.
        """
        card = await self._cards.get(card_id=card_id)
        if card is None:
            raise KeyError(f"카드를 찾을 수 없음: {card_id}")

        verdict, rationale = await self._evaluator(card, answer)

        new_sched = await self._srs.record_evaluation(
            card_id=card_id, verdict=verdict, now=now
        )

        return EvaluationOutcome(
            card_id=card_id,
            verdict=verdict,
            rationale=rationale,
            new_schedule=new_sched,
        )
