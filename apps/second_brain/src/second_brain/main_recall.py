"""Recall Orchestrator A2A 서버 진입점 (uvicorn).

실행:
    uv run --directory apps/second_brain python -m second_brain.main_recall

8004 포트에 listen.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

import uvicorn
from fastapi import FastAPI

from second_brain.composition import compose_services
from second_brain.observability_setup import configure_logging_for_main
from second_brain.presentation.recall_orchestrator import (
    create_recall_orchestrator_app,
)


def _mode_from_env() -> str:
    return os.environ.get("SECONDBRAIN_MODE", "real")


def main() -> None:
    """uvicorn 으로 recall 오케스트레이터 A2A 서버를 8004 포트에 띄운다."""
    configure_logging_for_main()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with compose_services(mode=_mode_from_env()) as composed:  # type: ignore[arg-type]
            inner_app = create_recall_orchestrator_app(service=composed.recall)
            app.router.routes.extend(inner_app.router.routes)
            yield

    app = FastAPI(title="recall-orchestrator", lifespan=lifespan)
    uvicorn.run(app, host="127.0.0.1", port=8004)


if __name__ == "__main__":
    main()
