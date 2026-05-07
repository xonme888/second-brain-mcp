"""composition root — 어댑터 조립 한 곳에 모은 진입점.

각 main 모듈(uvicorn 진입점, CLI, MCP Facade) 이 동일한 어댑터 조립을 사용
하도록 한다. DI 컨테이너 없이 순수 Python 함수로 명시적 조립 — 어떤 어댑터가
어떤 Settings 로 만들어지는지 한눈에 보인다.

mode 인자로 "fake" / "real" 을 선택해 학습/테스트와 운영을 분리한다.
- fake: 인메모리 + 가짜 어댑터, 외부 의존 없음 (개발/테스트)
- real: Neo4j + Chroma + OpenAI(LLM+임베딩) + Ollama(로컬 LLM/임베딩) + (선택) Obsidian
       Anthropic 어댑터는 코드만 두고 사용 안 함 — 후속에 다시 끼우려면 이 함수에서
       OpenAILLMClient 자리를 AnthropicLLMClient 로 교체.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Literal

import httpx

from second_brain.domain.capture_service import CaptureOrchestratorService
from second_brain.domain.entities import SourceKind
from second_brain.domain.ports import (
    CardRepositoryPort,
    KnowledgeGraphPort,
    SourceAdapterPort,
    SrsSchedulerPort,
)
from second_brain.domain.recall_service import RecallOrchestratorService
from second_brain.infrastructure.card_memory import InMemoryCardRepository
from second_brain.infrastructure.graph_memory import InMemoryKnowledgeGraph
from second_brain.infrastructure.source_markdown import MarkdownNoteAdapter
from second_brain.infrastructure.srs_sm2 import InMemorySrsScheduler
from shared.domain.ports import EmbeddingPort, LLMRouterPort, VectorStorePort
from shared.infra_embedding import (
    EmbeddingRouter,
    FakeExternalEmbedder,
    FakeLocalEmbedder,
    OllamaEmbedder,
    OpenAIEmbedder,
    OpenAIEmbeddingSettings,
)
from shared.infra_llm import (
    CallCounter,
    FakeExternalLLMClient,
    FakeLocalLLMClient,
    LLMRouter,
    OllamaLLMClient,
    OllamaSettings,
    OpenAILLMClient,
    OpenAILLMSettings,
)
from shared.infra_obsidian import (
    MarkdownVaultObsidianAdapter,
    NoopObsidianAdapter,
    ObsidianExporterPort,
    ObsidianSettings,
)
from shared.infra_vector import InMemoryVectorStore

Mode = Literal["fake", "real"]


@dataclass
class Composed:
    """조립된 두 도메인 서비스와 관련 자원."""

    capture: CaptureOrchestratorService
    recall: RecallOrchestratorService
    # lifespan 정리 책임 (httpx clients, neo4j driver 등) 은 호출자가 관리
    cleanup: list  # type: ignore[type-arg]


@asynccontextmanager
async def compose_services(
    *,
    mode: Mode = "fake",
) -> AsyncIterator[Composed]:
    """모드에 따라 어댑터를 조립해 capture / recall 서비스를 만든다.

    async context manager — 외부 자원(httpx 클라이언트, Neo4j driver 등) 의
    수명이 호출자의 lifespan 과 정확히 정렬된다.
    """
    cleanup: list = []

    cards: CardRepositoryPort = InMemoryCardRepository()
    srs: SrsSchedulerPort = InMemorySrsScheduler()

    source_adapters: dict[SourceKind, SourceAdapterPort] = {
        SourceKind.MARKDOWN: MarkdownNoteAdapter(),
    }

    if mode == "fake":
        embedding: EmbeddingPort = EmbeddingRouter(
            external=FakeExternalEmbedder(model_name="fake-openai", dim=8),
            local=FakeLocalEmbedder(model_name="fake-minilm", dim=8),
        )
        llm: LLMRouterPort = LLMRouter(
            external=FakeExternalLLMClient(model_name="fake-anthropic"),
            local=FakeLocalLLMClient(model_name="fake-ollama"),
        )
        vector_store: VectorStorePort = InMemoryVectorStore()
        graph: KnowledgeGraphPort = InMemoryKnowledgeGraph()
        obsidian: ObsidianExporterPort = NoopObsidianAdapter()
    else:
        # real 모드 — 진짜 어댑터 조립
        # 기본 외부 프로바이더는 OpenAI 한 곳 (LLM + 임베딩 같은 키로 처리, 단순함).
        # Anthropic 도 alternative 로 사용 가능 — `shared.infra_llm.AnthropicLLMClient`
        # 가 같은 ExternalLLMClientPort 를 만족하므로, 아래 OpenAILLMClient(...) 자리를
        # AnthropicLLMClient(api_key=AnthropicSettings().api_key, ...) 로 교체만 하면
        # 끝. 임베딩 자체는 Anthropic 이 제공하지 않아 OpenAIEmbedder 또는
        # OllamaEmbedder 와 조합 필요.
        openai_llm_settings = OpenAILLMSettings()
        openai_emb_settings = OpenAIEmbeddingSettings()
        ollama_settings = OllamaSettings()
        obs_settings = ObsidianSettings()

        # httpx 단일 클라이언트들 — lifespan 으로 정리
        # OpenAI 의 chat 과 embeddings 는 동일 base 라 한 클라이언트를 공유한다
        openai_http = httpx.AsyncClient(timeout=60.0)
        ollama_http = httpx.AsyncClient(timeout=120.0)
        web_http = httpx.AsyncClient(timeout=15.0)
        cleanup.extend([openai_http, ollama_http, web_http])

        llm = LLMRouter(
            external=OpenAILLMClient(
                api_key=openai_llm_settings.api_key,
                model_name=openai_llm_settings.llm_model,
                http_client=openai_http,
            ),
            local=OllamaLLMClient(
                base_url=ollama_settings.base_url,
                model_name=ollama_settings.llm_model,
                http_client=ollama_http,
            ),
            external_counter=CallCounter(daily_limit=openai_llm_settings.daily_limit),
        )
        embedding = EmbeddingRouter(
            external=OpenAIEmbedder(
                api_key=openai_emb_settings.api_key,
                model_name=openai_emb_settings.embed_model,
                http_client=openai_http,
            ),
            local=OllamaEmbedder(
                base_url=ollama_settings.base_url,
                model_name=ollama_settings.embed_model,
                http_client=ollama_http,
            ),
        )

        # Chroma — lazy import + 영속 디렉토리. cwd 가 패키지마다 달라지면 데이터가
        # 흩어지므로, 환경변수 SECONDBRAIN_CHROMA_PERSIST_DIR 로 절대 경로 권장.
        # 미설정 시 cwd 의 ./.secondbrain-data/chroma 사용 (개발 fallback).
        from shared.infra_vector import ChromaVectorStore

        from second_brain.infrastructure.storage_settings import StorageSettings

        storage_settings = StorageSettings()
        chroma_dir = storage_settings.chroma_persist_dir
        chroma_dir.mkdir(parents=True, exist_ok=True)
        vector_store = ChromaVectorStore(persist_directory=chroma_dir)

        # Neo4j — driver lifespan 관리
        from shared.infra_neo4j import (
            Neo4jSettings,
            healthcheck,
            initialize_indexes,
            make_driver,
        )

        from second_brain.infrastructure.graph_neo4j import (
            Neo4jKnowledgeGraphAdapter,
        )

        neo4j_settings = Neo4jSettings()
        driver = make_driver(settings=neo4j_settings)
        await healthcheck(driver=driver, database=neo4j_settings.database)
        await initialize_indexes(driver=driver, database=neo4j_settings.database)
        graph = Neo4jKnowledgeGraphAdapter(
            driver=driver, database=neo4j_settings.database
        )

        async def _close_neo4j():
            await driver.close()

        cleanup.append(_close_neo4j)

        # Obsidian — vault 미설정 시 NoopAdapter
        if obs_settings.vault_path is not None:
            obsidian = MarkdownVaultObsidianAdapter(vault_path=obs_settings.vault_path)
        else:
            obsidian = NoopObsidianAdapter()

        # Web 어댑터도 추가 (real 모드)
        from second_brain.infrastructure.source_web import WebClipAdapter
        from second_brain.infrastructure.source_youtube import (
            YoutubeTranscriptAdapter,
        )

        source_adapters[SourceKind.WEB] = WebClipAdapter(http_client=web_http)
        source_adapters[SourceKind.YOUTUBE] = YoutubeTranscriptAdapter()

    capture = CaptureOrchestratorService(
        source_adapters=source_adapters,
        embedding=embedding,
        vector_store=vector_store,
        llm=llm,
        graph=graph,
        cards=cards,
        srs=srs,
        obsidian=obsidian,
    )

    # recall 의 evaluator 는 본 단계에서 단순 더미 — 후속에서 LLM 평가로 교체
    async def _evaluator(card, answer: str):
        if "correct" in answer.lower() or "맞" in answer:
            return ("correct", "정답으로 판정")
        if "wrong" in answer.lower() or "틀" in answer:
            return ("wrong", "오답으로 판정")
        return ("partial", "부분 정답으로 판정")

    recall = RecallOrchestratorService(
        cards=cards, srs=srs, evaluator=_evaluator
    )

    composed = Composed(capture=capture, recall=recall, cleanup=cleanup)

    try:
        yield composed
    finally:
        # cleanup — httpx 클라이언트와 callable 모두 처리
        for item in cleanup:
            try:
                if callable(item):
                    if hasattr(item, "__await__"):
                        await item  # type: ignore[misc]
                    else:
                        result = item()
                        if hasattr(result, "__await__"):
                            await result
                elif hasattr(item, "aclose"):
                    await item.aclose()
            except Exception:
                # cleanup 실패는 다른 자원 정리를 막지 않게 swallow
                pass
