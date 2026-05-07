"""WebClipAdapter — URL 을 받아 본문을 추출하는 SourceAdapterPort 구현.

trafilatura 로 HTML 본문(광고/네비게이션 제거된 메인 콘텐츠) 을 뽑아낸다.
URL fetch 는 httpx 로 직접 — trafilatura 의 fetch_url 은 동기라 async 흐름과
어울리지 않는다.

raw_payload 형태:
    {"url": "https://example.com/article"}
"""

from __future__ import annotations

from datetime import datetime

import httpx
import trafilatura

from second_brain.domain.entities import Source, SourceKind


class WebClipAdapter:
    """SourceAdapterPort 를 만족하는 웹 본문 추출 어댑터.

    httpx.AsyncClient 는 외부에서 주입받아 lifespan 으로 관리된다 — 매 호출마다
    새 클라이언트를 만들지 않는다.
    """

    def __init__(self, *, http_client: httpx.AsyncClient) -> None:
        """주입된 http 클라이언트로 어댑터를 구성한다."""
        self._http = http_client

    @property
    def supported_kind(self) -> SourceKind:
        return SourceKind.WEB

    async def extract(
        self,
        *,
        raw_payload: dict,
        source_id: str,
        captured_at: datetime,
    ) -> tuple[str, Source]:
        """URL 을 fetch 하고 trafilatura 로 본문을 추출한다.

        URL 이 비어 있으면 ValueError. fetch 실패는 RuntimeError. 본문 추출
        결과가 비어 있으면 (광고만 있는 페이지 등) ValueError 로 일찍 막는다 —
        빈 텍스트는 캡처 의미가 없다.
        """
        url = str(raw_payload.get("url", "")).strip()
        if not url:
            raise ValueError("WebClipAdapter: raw_payload.url 이 비어 있습니다")

        # 일부 사이트는 봇 차단을 위해 User-Agent 검사 — 적절한 헤더 부착
        response = await self._http.get(
            url,
            headers={
                "user-agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            },
            follow_redirects=True,
            timeout=15.0,
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"WebClipAdapter fetch 실패 (status={response.status_code}): {url}"
            )

        # trafilatura 는 동기 함수라 그대로 호출 — 빠르고 가벼우므로 비동기 실행자
        # 위임은 본 단계에서 생략. 큰 문서가 일반적이라면 to_thread 로 옮기는 게 안전.
        extracted = trafilatura.extract(
            response.text,
            include_comments=False,
            include_tables=False,
            no_fallback=False,
        )

        text = (extracted or "").strip()
        if not text:
            raise ValueError(
                f"WebClipAdapter: URL 에서 본문을 추출하지 못했습니다 ({url}). "
                f"광고만 있거나 JavaScript 렌더 페이지일 수 있습니다."
            )

        source = Source(
            id=source_id,
            kind=SourceKind.WEB,
            uri=url,
            captured_at=captured_at,
        )
        return text, source
