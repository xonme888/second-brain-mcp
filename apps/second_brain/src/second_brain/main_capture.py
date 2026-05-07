"""Capture Orchestrator A2A 서버 진입점 (uvicorn 으로 실행).

실행:
    uv run --directory apps/second_brain python -m second_brain.main_capture

기본은 real 모드 — Neo4j / Ollama / Anthropic 등 진짜 어댑터를 조립한다.
SECONDBRAIN_MODE=fake 로 환경변수를 주면 가짜 어댑터(인메모리) 로 부팅 가능.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

import uvicorn
from fastapi import FastAPI

from second_brain.composition import compose_services
from second_brain.observability_setup import configure_logging_for_main
from second_brain.presentation.capture_orchestrator import (
    create_capture_orchestrator_app,
)


def _mode_from_env() -> str:
    """SECONDBRAIN_MODE 가 'fake' 면 fake, 아니면 real."""
    return os.environ.get("SECONDBRAIN_MODE", "real")


def main() -> None:
    """uvicorn 으로 capture 오케스트레이터 A2A 서버를 8003 포트에 띄운다."""
    configure_logging_for_main()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """compose_services 의 async context 를 FastAPI lifespan 에 연결한다."""
        async with compose_services(mode=_mode_from_env()) as composed:  # type: ignore[arg-type]
            # 실제 앱 객체 안의 라우트가 composed.capture 를 부를 수 있도록
            # 인스턴스를 전역에 박는다 (composition root 패턴의 제약)
            inner_app = create_capture_orchestrator_app(service=composed.capture)
            # 주입된 inner app 의 라우트를 위쪽 app 으로 합친다
            app.router.routes.extend(inner_app.router.routes)
            yield

    app = FastAPI(title="capture-orchestrator", lifespan=lifespan)
    uvicorn.run(app, host="127.0.0.1", port=8003)


if __name__ == "__main__":
    main()
