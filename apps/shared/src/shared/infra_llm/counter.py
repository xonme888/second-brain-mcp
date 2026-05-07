"""LLM 호출 비용 가드 — 일일 호출 상한을 강제하는 카운터.

LLM 비용은 잘못 짠 루프 한 번으로도 빠르게 누적될 수 있다. CallCounter 는
자정 기준 일일 호출 횟수를 세고 상한을 넘으면 즉시 예외로 호출을 막는다.
이는 라우터의 외부 클라이언트 측에만 적용한다 — 로컬 호출은 비용이 없으므로
카운팅하지 않는다.

본 단계의 카운터는 인메모리이며 프로세스 재시작 시 초기화된다. 이는 학습/
포트폴리오 단계의 의식적 단순화로, 영구 저장이 필요해지면 어댑터를 갈아
끼울 수 있도록 인터페이스가 좁다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


class DailyCallLimitExceeded(RuntimeError):
    """오늘 외부 LLM 호출 상한을 초과해 호출이 차단됐음을 알린다.

    호출자는 이 예외를 잡아 사용자에게 안내하거나 다음 날까지 대기해야
    한다. 자동 재시도는 비용이 더 나가는 행위라 절대 하지 않는다.
    """

    def __init__(self, *, used: int, limit: int) -> None:
        super().__init__(
            f"오늘 외부 LLM 호출 상한 {limit} 회를 초과했습니다 (사용: {used})."
        )
        self.used = used
        self.limit = limit


@dataclass
class CallCounter:
    """일일 단위 외부 호출 카운터.

    increment() 를 호출하면 오늘 사용량이 1 늘고, 상한을 넘으면
    DailyCallLimitExceeded 가 발생한다. 날짜가 바뀌면 자동으로 카운트가 0 으로
    리셋된다 — 자정에 별도 작업이 필요 없게 한다.
    """

    daily_limit: int
    _today: date = field(default_factory=date.today)
    _used_today: int = 0

    @property
    def used_today(self) -> int:
        """오늘(인스턴스 기준 자정) 사용한 호출 횟수."""
        self._roll_over_if_new_day()
        return self._used_today

    def increment(self) -> None:
        """호출 1건을 기록한다. 상한 초과 시 즉시 예외를 던진다.

        호출 직전이 아니라 직후에 부르면 상한 검증이 한 박자 늦어 위험하다 —
        반드시 외부 호출 직전에 호출해야 한다. LLMRouter 가 이 순서를 지킨다.
        """
        self._roll_over_if_new_day()
        if self._used_today >= self.daily_limit:
            raise DailyCallLimitExceeded(
                used=self._used_today, limit=self.daily_limit
            )
        self._used_today += 1

    def _roll_over_if_new_day(self) -> None:
        """오늘 날짜가 바뀌었으면 카운트를 0 으로 리셋한다."""
        today = date.today()
        if today != self._today:
            self._today = today
            self._used_today = 0
