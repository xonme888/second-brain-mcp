"""MarkdownNoteAdapter — 인라인 마크다운 텍스트를 정규화하는 어댑터.

일기, QT, 메모, 생각 정리 등 사용자가 직접 입력하는 텍스트를 처리한다. 광고/
잡음 정제는 거의 필요 없고 앞뒤 공백 제거와 빈 문장 처리 정도만 한다.

raw_payload 의 형태:
    {"text": "사용자가 입력한 마크다운 텍스트"}
"""

from __future__ import annotations

from datetime import datetime

from second_brain.domain.entities import Source, SourceKind


class MarkdownNoteAdapter:
    """SourceAdapterPort 를 만족하는 마크다운 입력 어댑터.

    text 필드를 받아 앞뒤 공백 제거 후 그대로 돌려준다. 입력 메타에는 uri 가
    없으므로 Source.uri = None 으로 표시한다.
    """

    @property
    def supported_kind(self) -> SourceKind:
        return SourceKind.MARKDOWN

    async def extract(
        self, *, raw_payload: dict, source_id: str, captured_at: datetime
    ) -> tuple[str, Source]:
        """text 필드를 추출하고 Source 메타와 함께 돌려준다.

        text 가 비었으면 ValueError — 빈 텍스트는 캡처 의미가 없어 일찍 막는다.
        """
        text = str(raw_payload.get("text", "")).strip()
        if not text:
            raise ValueError(
                "MarkdownNoteAdapter: raw_payload.text 가 비어 있습니다."
            )

        source = Source(
            id=source_id,
            kind=SourceKind.MARKDOWN,
            uri=None,
            captured_at=captured_at,
        )
        return text, source
