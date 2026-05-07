"""Obsidian export 어댑터의 sensitivity 가드와 vault 파일 작성 동작 검증.

핵심 단언: private 카드는 vault 디렉토리에 어떤 파일도 만들지 않는다.
이 게이트는 LLMRouter 의 sensitivity 분기와 같은 정책의 두 번째 적용이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from shared.domain.values import Sensitivity
from shared.infra_obsidian import (
    ExportableCard,
    ExportResult,
    MarkdownVaultObsidianAdapter,
    NoopObsidianAdapter,
    ObsidianExporterPort,
    ObsidianSettings,
)


# 테스트용 가짜 카드 — 도메인 Card 의 최소 인터페이스 만족
@dataclass(frozen=True)
class _가짜카드:
    """ExportableCard 구조적 타입을 만족하는 테스트용 dataclass."""

    id: str
    title: str
    summary: str
    tags: list[str]
    sensitivity: Sensitivity
    source_uri: str | None
    linked_card_ids: list[str]


def _카드_생성(
    *,
    sensitivity: Sensitivity = "public",
    id: str = "card-001",
    title: str = "확증편향 정리",
    linked_card_ids: list[str] | None = None,
) -> _가짜카드:
    """기본값으로 빠르게 카드를 만든다."""
    return _가짜카드(
        id=id,
        title=title,
        summary="확증편향이란 자기 가설에 부합하는 정보만 받아들이는 경향이다.",
        tags=["심리학", "인지편향"],
        sensitivity=sensitivity,
        source_uri="https://youtu.be/example",
        linked_card_ids=linked_card_ids or [],
    )


class Test_Port_만족:
    """두 어댑터 모두 ObsidianExporterPort 를 만족한다."""

    def test_MarkdownVault_어댑터(self, tmp_path: Path) -> None:
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        assert isinstance(adapter, ObsidianExporterPort)

    def test_Noop_어댑터(self) -> None:
        adapter = NoopObsidianAdapter()
        assert isinstance(adapter, ObsidianExporterPort)


class Test_public_카드_export:
    """public 카드는 vault 에 마크다운 파일로 작성된다."""

    async def test_파일_생성과_파일명_규칙(self, tmp_path: Path) -> None:
        # Given
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        card = _카드_생성(id="card-abc-123", title="확증편향 정리")

        # When
        result = await adapter.export_card(card=card)

        # Then — file_path 가 채워지고 실제 파일 존재
        assert result.skipped is False
        assert result.file_path is not None
        assert result.file_path.exists()
        # 파일명: {slug}__{card_id}.md (slug 는 title 기반)
        assert result.file_path.name.endswith("__card-abc-123.md")

    async def test_frontmatter에_메타가_들어간다(self, tmp_path: Path) -> None:
        # Given
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        card = _카드_생성()

        # When
        result = await adapter.export_card(card=card)

        # Then
        assert result.file_path is not None
        content = result.file_path.read_text(encoding="utf-8")
        assert content.startswith("---\n")
        assert "card_id: card-001" in content
        assert "sensitivity: public" in content
        assert "generated_by: second-brain" in content
        assert "심리학" in content
        assert "인지편향" in content

    async def test_본문에_요약과_wikilink가_들어간다(self, tmp_path: Path) -> None:
        # Given
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        card = _카드_생성(linked_card_ids=["card-002", "card-003"])

        # When
        result = await adapter.export_card(card=card)

        # Then
        content = result.file_path.read_text(encoding="utf-8")  # type: ignore[union-attr]
        assert "확증편향이란" in content  # 요약 본문
        # 약한 wikilink — Obsidian Graph View 가 인식하는 형태
        assert "[[card-002]]" in content
        assert "[[card-003]]" in content


class Test_private_카드_차단:
    """private 카드는 vault 에 절대 파일을 만들지 않는다 (핵심 안전 게이트)."""

    async def test_파일_생성_0건과_skipped_표지(self, tmp_path: Path) -> None:
        # Given
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        card = _카드_생성(sensitivity="private", id="qt-001", title="오늘의 묵상")

        # 파일 카운트 baseline
        before = list(tmp_path.iterdir())

        # When
        result = await adapter.export_card(card=card)

        # Then — 어떤 파일도 생성되지 않음
        after = list(tmp_path.iterdir())
        assert before == after
        assert result.skipped is True
        assert result.reason is not None
        assert "private" in result.reason
        assert result.file_path is None

    async def test_여러_private_카드_연속_export도_파일_0건(self, tmp_path: Path) -> None:
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)

        for i in range(5):
            await adapter.export_card(
                card=_카드_생성(sensitivity="private", id=f"qt-{i}")
            )

        assert list(tmp_path.iterdir()) == []


class Test_Noop_어댑터_동작:
    """vault_path 가 미설정인 경우 자동으로 사용되는 비활성 구현."""

    async def test_public_카드도_no_op_으로_skipped(self) -> None:
        adapter = NoopObsidianAdapter()
        result = await adapter.export_card(card=_카드_생성())
        assert result.skipped is True
        assert result.file_path is None

    async def test_delete도_no_op(self) -> None:
        adapter = NoopObsidianAdapter()
        result = await adapter.delete_card(card_id="anything")
        assert result.skipped is True


class Test_삭제_연산:
    """delete_card 는 존재하면 삭제, 없으면 조용히 통과."""

    async def test_존재하는_파일을_삭제한다(self, tmp_path: Path) -> None:
        # Given — public 카드를 한 번 export 해서 파일 만들어두고
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        card = _카드_생성(id="del-1")
        export_result = await adapter.export_card(card=card)
        assert export_result.file_path is not None
        assert export_result.file_path.exists()

        # When
        del_result = await adapter.delete_card(card_id="del-1")

        # Then
        assert del_result.skipped is False
        assert not export_result.file_path.exists()

    async def test_없는_파일_삭제는_조용히_통과(self, tmp_path: Path) -> None:
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        result = await adapter.delete_card(card_id="존재하지-않는-id")
        # skipped=False (시도는 했음), 단 파일은 원래 없었음
        assert result.skipped is False


class Test_업데이트_재export:
    """같은 카드 id 로 다시 export 하면 같은 파일을 덮어쓴다."""

    async def test_같은_id_두번_export는_파일_1개만(self, tmp_path: Path) -> None:
        adapter = MarkdownVaultObsidianAdapter(vault_path=tmp_path)
        card_v1 = _카드_생성(id="upd-1", title="버전 1")
        card_v2 = _가짜카드(
            id="upd-1",
            title="버전 2",
            summary="갱신된 요약",
            tags=["갱신"],
            sensitivity="public",
            source_uri=None,
            linked_card_ids=[],
        )

        # When
        await adapter.export_card(card=card_v1)
        result = await adapter.export_card(card=card_v2)

        # Then — 파일 1개, 마지막 내용 반영
        files = list(tmp_path.glob("*__upd-1.md"))
        assert len(files) == 1
        content = files[0].read_text(encoding="utf-8")
        assert "갱신된 요약" in content


class Test_ObsidianSettings:
    """vault_path 환경변수 로딩."""

    def test_vault_path_미설정시_None(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SECONDBRAIN_OBSIDIAN_VAULT_PATH", raising=False)
        s = ObsidianSettings()
        assert s.vault_path is None

    def test_vault_path_설정시_Path_객체(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("SECONDBRAIN_OBSIDIAN_VAULT_PATH", str(tmp_path))
        s = ObsidianSettings()
        assert s.vault_path == tmp_path


class Test_ExportResult_불변:
    """ExportResult 는 frozen dataclass."""

    def test_생성_후_수정_불가(self) -> None:
        from dataclasses import FrozenInstanceError

        r = ExportResult(skipped=True, reason="private", file_path=None)
        with pytest.raises(FrozenInstanceError):
            r.skipped = False  # type: ignore[misc]
