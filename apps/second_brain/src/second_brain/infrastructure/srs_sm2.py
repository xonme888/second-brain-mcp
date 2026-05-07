"""InMemorySrsScheduler — SrsSchedulerPort 의 SM-2 알고리즘 구현 (인메모리).

SM-2 의 단순화 버전:
- correct: ease 유지(0.1 약간 증가, 최대 2.7), interval = interval * ease (정수)
- partial: ease -0.15 (최소 1.3), interval = interval (변화 없음)
- wrong: ease -0.2 (최소 1.3), interval = 1, repetitions = 0

실제 운영용 SM-2 는 더 정교한 변형이 있지만 본 단계에서는 본질만 구현해
회상 흐름이 순환하는 것을 우선 검증한다.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from second_brain.domain.entities import ReviewSchedule
from shared.domain.values import CardId

_EASE_MIN = 1.3
_EASE_MAX = 2.7


class InMemorySrsScheduler:
    """SrsSchedulerPort 의 인메모리 + SM-2 구현."""

    def __init__(self) -> None:
        self._schedules: dict[CardId, ReviewSchedule] = {}
        self._next_id = 0

    async def schedule(
        self, *, card_id: CardId, now: datetime
    ) -> ReviewSchedule:
        """카드를 SRS 에 등록한다. 이미 있으면 기존 일정 반환."""
        if card_id in self._schedules:
            return self._schedules[card_id]

        self._next_id += 1
        sched = ReviewSchedule.initial(
            id=f"rs-{self._next_id}", card_id=card_id, now=now
        )
        self._schedules[card_id] = sched
        return sched

    async def list_due(
        self, *, now: datetime, limit: int
    ) -> list[ReviewSchedule]:
        """due_at <= now 인 일정을 due_at 오름차순(오래된 것부터) 으로 돌려준다."""
        due = [s for s in self._schedules.values() if s.due_at <= now]
        due.sort(key=lambda s: s.due_at)
        return due[:limit]

    async def record_evaluation(
        self, *, card_id: CardId, verdict: str, now: datetime
    ) -> ReviewSchedule:
        """평가 결과로 SM-2 상태를 갱신한다.

        verdict 가 알려지지 않은 값이면 ValueError. 일정이 없으면 KeyError.
        """
        if card_id not in self._schedules:
            raise KeyError(f"등록되지 않은 카드: {card_id}")

        old = self._schedules[card_id]
        new = self._sm2_갱신(old, verdict=verdict, now=now)
        self._schedules[card_id] = new
        return new

    def _sm2_갱신(
        self, sched: ReviewSchedule, *, verdict: str, now: datetime
    ) -> ReviewSchedule:
        """SM-2 변형 — verdict 별 분기."""
        if verdict == "correct":
            new_ease = min(sched.ease_factor + 0.1, _EASE_MAX)
            new_reps = sched.repetitions + 1
            new_interval = max(1, int(sched.interval_days * new_ease))
        elif verdict == "partial":
            new_ease = max(sched.ease_factor - 0.15, _EASE_MIN)
            new_reps = sched.repetitions
            new_interval = sched.interval_days
        elif verdict == "wrong":
            new_ease = max(sched.ease_factor - 0.2, _EASE_MIN)
            new_reps = 0
            new_interval = 1
        else:
            raise ValueError(
                f"알 수 없는 verdict: {verdict}. correct/partial/wrong 중 하나여야 합니다."
            )

        return replace(
            sched,
            ease_factor=new_ease,
            repetitions=new_reps,
            interval_days=new_interval,
            due_at=now + timedelta(days=new_interval),
            last_reviewed_at=now,
        )
