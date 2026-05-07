"""캡처 흐름 + Obsidian export 통합 테스트.

vault 가 활성화된 환경에서:
- public 캡처 → vault 에 .md 파일 생성됨
- private 캡처 → vault 에 파일 0건 (sensitivity 게이트 검증)
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from second_brain.domain.capture_service import (
    CaptureOrchestratorService,
    CaptureRequest,
)
from second_brain.domain.entities import SourceKind
from second_brain.infrastructure.card_memory import InMemoryCardRepository
from second_brain.infrastructure.graph_memory import InMemoryKnowledgeGraph
from second_brain.infrastructure.source_markdown import MarkdownNoteAdapter
from second_brain.infrastructure.srs_sm2 import InMemorySrsScheduler
from shared.infra_embedding import (
    EmbeddingRouter,
    FakeExternalEmbedder,
    FakeLocalEmbedder,
)
from shared.infra_llm import (
    FakeExternalLLMClient,
    FakeLocalLLMClient,
    LLMRouter,
)
from shared.infra_obsidian import MarkdownVaultObsidianAdapter
from shared.infra_vector import InMemoryVectorStore


def _이제() -> datetime:
    return datetime(2026, 5, 8, 10, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def vault_활성화_서비스(
    tmp_path: Path,
) -> tuple[CaptureOrchestratorService, Path]:
    """진짜 MarkdownVaultObsidianAdapter 를 주입한 서비스를 만든다.

    vault 디렉토리는 pytest tmp_path 로 격리되어 다른 테스트에 영향 없다.
    """
    obsidian = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
    service = CaptureOrchestratorService(
        source_adapters={SourceKind.MARKDOWN: MarkdownNoteAdapter()},
        embedding=EmbeddingRouter(
            external=FakeExternalEmbedder(model_name="fake-ext", dim=8),
            local=FakeLocalEmbedder(model_name="fake-local", dim=8),
        ),
        vector_store=InMemoryVectorStore(),
        llm=LLMRouter(
            external=FakeExternalLLMClient(model_name="fake-ext"),
            local=FakeLocalLLMClient(model_name="fake-local"),
        ),
        graph=InMemoryKnowledgeGraph(),
        cards=InMemoryCardRepository(),
        srs=InMemorySrsScheduler(),
        obsidian=obsidian,
    )
    return service, tmp_path


class Test_public_캡처는_vault에_파일_생성:
    """public 캡처가 정상 끝나면 vault 에 .md 한 개가 생성된다."""

    async def test_파일_생성_확인(
        self, vault_활성화_서비스: tuple[CaptureOrchestratorService, Path]
    ) -> None:
        service, vault = vault_활성화_서비스

        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "확증편향 메모"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )

        assert result.exported is True
        files = list(vault.glob("*.md"))
        assert len(files) == 1
        assert result.card_id in files[0].name


class Test_private_캡처는_vault에_파일_0건:
    """SB-M4 핵심 게이트 — private 입력 시 vault 변화 0."""

    async def test_파일_0건_단언(
        self, vault_활성화_서비스: tuple[CaptureOrchestratorService, Path]
    ) -> None:
        service, vault = vault_활성화_서비스

        before = list(vault.iterdir())

        result = await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "오늘의 묵상"},
                declared_sensitivity="private",
            ),
            now=_이제(),
        )

        after = list(vault.iterdir())
        assert before == after, f"private 캡처가 vault 에 파일을 만들었음: {after}"
        assert result.exported is False

    async def test_여러_private_연속도_파일_0건(
        self, vault_활성화_서비스: tuple[CaptureOrchestratorService, Path]
    ) -> None:
        service, vault = vault_활성화_서비스

        for i in range(3):
            await service.capture(
                request=CaptureRequest(
                    source_kind=SourceKind.MARKDOWN,
                    raw_payload={"text": f"민감 메모 {i}"},
                    declared_sensitivity="private",
                ),
                now=_이제(),
            )

        assert list(vault.iterdir()) == []


class Test_혼합_입력에서_public만_export:
    """public 과 private 을 섞어 캡처하면 vault 에는 public 카드만 보인다."""

    async def test_public_2건_private_2건_혼합(
        self, vault_활성화_서비스: tuple[CaptureOrchestratorService, Path]
    ) -> None:
        service, vault = vault_활성화_서비스

        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "공개 1"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )
        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "묵상 1"},
                declared_sensitivity="private",
            ),
            now=_이제(),
        )
        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "공개 2"},
                declared_sensitivity="public",
            ),
            now=_이제(),
        )
        await service.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": "묵상 2"},
                declared_sensitivity="private",
            ),
            now=_이제(),
        )

        files = list(vault.glob("*.md"))
        assert len(files) == 2  # public 만
