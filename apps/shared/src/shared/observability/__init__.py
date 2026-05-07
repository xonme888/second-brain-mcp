"""observability — 로깅·메트릭·트레이싱 횡단 관심사.

본 단계에서는 structlog 기반 JSON 구조화 로깅만 제공한다. OpenTelemetry
같은 분산 트레이싱은 이후 단계에서 추가 가능하다.
"""

from shared.observability.logging import (
    bind_context,
    clear_context,
    configure_logging,
    get_logger,
)

__all__ = [
    "bind_context",
    "clear_context",
    "configure_logging",
    "get_logger",
]
