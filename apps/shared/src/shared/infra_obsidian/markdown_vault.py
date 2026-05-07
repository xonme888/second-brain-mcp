"""MarkdownVaultObsidianAdapter — 카드를 vault 디렉토리에 마크다운으로 작성하는 어댑터.

vault 디렉토리에 `{slug}__{card_id}.md` 형태로 파일을 생성한다. 파일 본문은
- frontmatter (yaml) — card_id, sensitivity, tags, source, generated_by 등 메타
- 요약 본문
- 연결된 카드들로 가는 약한 wikilink (`[[card-id]]` 형태)

핵심 안전 게이트는 메서드 진입 첫 줄의 sensitivity 검사 — private 카드가
들어오면 파일을 만들지 않고 즉시 ExportResult(skipped=True) 를 돌려준다.
"""

from __future__ import annotations

import re
from pathlib import Path

from shared.domain.values import is_private
from shared.infra_obsidian.exportable import ExportableCard, ExportResult


class MarkdownVaultObsidianAdapter:
    """vault 디렉토리에 마크다운 파일로 카드를 export 하는 어댑터.

    이 어댑터는 vault_path 가 명시적으로 주어진 경우에만 사용된다 — 미설정
    환경에서는 NoopObsidianAdapter 가 대신 사용된다.
    """

    def __init__(self, *, vault_path: Path) -> None:
        """vault 디렉토리 경로를 받아 어댑터를 구성한다.

        디렉토리가 없으면 자동으로 만든다 — 사용자의 vault 가 비어 있는 새
        설치 상태를 자연스럽게 지원하기 위함이다.
        """
        self._vault_path = vault_path
        self._vault_path.mkdir(parents=True, exist_ok=True)

    async def export_card(self, *, card: ExportableCard) -> ExportResult:
        """카드를 vault 에 마크다운 파일로 쓴다 (public 만).

        진입 첫 줄에서 sensitivity 를 검사해 private 카드는 즉시 skip 한다 —
        이 한 줄이 본 프로젝트의 핵심 안전 게이트다.
        """
        # 핵심 가드 — 첫 줄. 다른 어떤 처리도 이 검사를 우회하지 못한다.
        if is_private(card.sensitivity):
            return ExportResult(
                skipped=True,
                reason="private 카드는 vault 에 export 하지 않는다",
                file_path=None,
            )

        # 같은 card_id 의 기존 파일이 다른 슬러그(예: 제목이 바뀐 경우) 로 남아
        # 있으면 먼저 제거한다 — 한 카드는 vault 에 항상 한 파일만 존재해야 한다.
        for old_path in self._vault_path.glob(f"*__{card.id}.md"):
            old_path.unlink()

        file_path = self._파일_경로_계산(card_id=card.id, title=card.title)
        body = self._마크다운_본문_생성(card)
        file_path.write_text(body, encoding="utf-8")

        return ExportResult(skipped=False, reason=None, file_path=file_path)

    async def delete_card(self, *, card_id: str) -> ExportResult:
        """주어진 card_id 가 접미사로 붙은 파일을 vault 에서 찾아 삭제한다.

        파일이 없으면 조용히 통과 — 멱등 동작.
        """
        for path in self._vault_path.glob(f"*__{card_id}.md"):
            path.unlink()
            return ExportResult(skipped=False, reason=None, file_path=path)

        return ExportResult(skipped=False, reason="해당 id의 파일이 없음", file_path=None)

    # -----------------------------------------------------------------------
    # 내부 헬퍼
    # -----------------------------------------------------------------------

    def _파일_경로_계산(self, *, card_id: str, title: str) -> Path:
        """`{slug}__{card_id}.md` 형태의 안전한 파일 경로를 계산한다.

        slug 는 title 에서 파일시스템에 안전한 문자만 추출한다. 한글은 그대로
        보존하고 공백/특수문자는 하이픈으로 정규화한다.
        """
        slug = self._슬러그_생성(title)
        return self._vault_path / f"{slug}__{card_id}.md"

    @staticmethod
    def _슬러그_생성(title: str) -> str:
        """제목에서 파일명에 안전한 슬러그를 만든다.

        한글/영문/숫자는 보존, 공백·특수문자는 하이픈으로 변환, 연속 하이픈은
        하나로 압축. 길이 제한 50자.
        """
        # 한글 음절(가-힣), 영문, 숫자, 공백, 하이픈만 남기고 나머지 제거
        cleaned = re.sub(r"[^\w가-힣\s\-]", "", title, flags=re.UNICODE)
        # 공백 → 하이픈, 연속 하이픈 → 단일
        slug = re.sub(r"[\s\-]+", "-", cleaned).strip("-")
        return slug[:50] if slug else "untitled"

    @staticmethod
    def _마크다운_본문_생성(card: ExportableCard) -> str:
        """frontmatter + 요약 + wikilink 가 결합된 마크다운 텍스트를 만든다."""
        # frontmatter — 본 시스템이 만든 파일임을 표시 (수동 편집 분리)
        tags_yaml = "\n".join(f"  - {t}" for t in card.tags) if card.tags else "  []"
        source_line = (
            f"source: {card.source_uri}" if card.source_uri else "source: null"
        )
        frontmatter = (
            "---\n"
            f"card_id: {card.id}\n"
            f"sensitivity: {card.sensitivity}\n"
            f"tags:\n{tags_yaml}\n"
            f"{source_line}\n"
            "generated_by: second-brain\n"
            "---\n\n"
        )

        # 본문 — 제목 + 요약
        body = f"# {card.title}\n\n{card.summary}\n"

        # wikilink — 연결된 카드로 가는 약한 링크
        if card.linked_card_ids:
            links = "\n".join(f"- [[{cid}]]" for cid in card.linked_card_ids)
            body += f"\n## 연결\n\n{links}\n"

        return frontmatter + body
