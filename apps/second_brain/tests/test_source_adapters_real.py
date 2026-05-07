"""실제 SourceAdapter (Web / YouTube) 단위 테스트.

진짜 네트워크 호출 없이 mock 으로 어댑터 동작을 검증한다. WebClipAdapter 는
httpx.MockTransport 로, YoutubeTranscriptAdapter 는 monkeypatch 로 yt-dlp 호출을
가짜로 대체한다.

VTT 파싱은 외부 의존이 없으므로 직접 입력 문자열로 단언한다.
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from second_brain.domain.entities import SourceKind
from second_brain.domain.ports import SourceAdapterPort
from second_brain.infrastructure.source_web import WebClipAdapter
from second_brain.infrastructure.source_youtube import (
    YoutubeTranscriptAdapter,
    _vtt_파싱,
)


def _이제() -> datetime:
    return datetime(2026, 5, 8, 10, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# WebClipAdapter
# ---------------------------------------------------------------------------


_샘플_HTML = """
<!DOCTYPE html>
<html>
<head><title>테스트 페이지</title></head>
<body>
<header>네비게이션 메뉴 광고 영역</header>
<main>
<article>
<h1>확증편향에 대한 글</h1>
<p>확증편향은 자기 가설에 부합하는 정보만 선택적으로 받아들이는 인지편향이다.
이 글에서는 확증편향이 일상생활과 의사결정에 미치는 영향을 살펴본다.
메타인지를 통해 이를 어떻게 완화할 수 있는지 다룬다.</p>
<p>여러 연구에서 확증편향이 정치적 양극화의 원인으로 지목되어 왔다.
SNS 알고리즘이 이를 더욱 강화한다는 분석도 있다.</p>
</article>
</main>
<footer>저작권 안내 광고 푸터</footer>
</body>
</html>
"""


class Test_WebClipAdapter:
    """webclip 어댑터의 본문 추출 동작."""

    def test_Port_만족(self) -> None:
        adapter = WebClipAdapter(
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        )
        assert isinstance(adapter, SourceAdapterPort)
        assert adapter.supported_kind == SourceKind.WEB

    async def test_정상_HTML에서_본문_추출(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text=_샘플_HTML)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            adapter = WebClipAdapter(http_client=http)
            text, source = await adapter.extract(
                raw_payload={"url": "https://example.com/article"},
                source_id="src-1",
                captured_at=_이제(),
            )

        assert "확증편향" in text
        assert "광고" not in text  # trafilatura 가 광고를 걸러냈음
        assert source.kind == SourceKind.WEB
        assert source.uri == "https://example.com/article"

    async def test_빈_URL은_ValueError(self) -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as http:
            adapter = WebClipAdapter(http_client=http)
            with pytest.raises(ValueError, match="url"):
                await adapter.extract(
                    raw_payload={"url": ""},
                    source_id="src-1",
                    captured_at=_이제(),
                )

    async def test_4xx_응답은_RuntimeError(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, text="not found")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            adapter = WebClipAdapter(http_client=http)
            with pytest.raises(RuntimeError, match="404"):
                await adapter.extract(
                    raw_payload={"url": "https://example.com/missing"},
                    source_id="src-1",
                    captured_at=_이제(),
                )

    async def test_본문_추출_실패시_ValueError(self) -> None:
        # 광고만 있는 빈 페이지 — trafilatura 가 본문을 못 뽑는다
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="<html><body></body></html>")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            adapter = WebClipAdapter(http_client=http)
            with pytest.raises(ValueError, match="본문"):
                await adapter.extract(
                    raw_payload={"url": "https://example.com/empty"},
                    source_id="src-1",
                    captured_at=_이제(),
                )


# ---------------------------------------------------------------------------
# YoutubeTranscriptAdapter (yt-dlp 호출은 monkeypatch)
# ---------------------------------------------------------------------------


_샘플_VTT = """WEBVTT

NOTE
This is a sample subtitle file

1
00:00:00.000 --> 00:00:03.500
안녕하세요 여러분 오늘은 확증편향에 대해 이야기하겠습니다

2
00:00:03.500 --> 00:00:07.000
확증편향이란 자기 가설에 부합하는 <b>정보만</b> 받아들이는 경향입니다
"""


class Test_VTT_파싱:
    """순수 함수 — 외부 의존 없이 직접 검증."""

    def test_시간_코드와_메타_제거(self) -> None:
        text = _vtt_파싱(_샘플_VTT)
        assert "안녕하세요" in text
        assert "확증편향" in text
        # 시간 코드, 번호, NOTE, HTML 태그 모두 제거됨
        assert "-->" not in text
        assert "WEBVTT" not in text
        assert "<b>" not in text
        assert "NOTE" not in text

    def test_빈_VTT(self) -> None:
        assert _vtt_파싱("WEBVTT\n\n") == ""


class Test_YoutubeTranscriptAdapter:
    """어댑터 동작은 yt-dlp 호출을 monkeypatch 로 가로채 검증."""

    def test_Port_만족(self) -> None:
        adapter = YoutubeTranscriptAdapter()
        assert isinstance(adapter, SourceAdapterPort)
        assert adapter.supported_kind == SourceKind.YOUTUBE

    async def test_정상_자막_추출(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given — yt-dlp / urllib 둘 다 mock
        def fake_yt_정보(url: str) -> dict:
            return {
                "subtitles": {
                    "ko": [{"url": "https://fake/ko.vtt", "ext": "vtt"}]
                },
                "automatic_captions": {},
            }

        def fake_텍스트_조립(info: dict) -> str:
            return "안녕하세요 자막 본문입니다"

        # 어댑터가 사용하는 두 헬퍼를 가짜로 교체
        from second_brain.infrastructure import source_youtube

        monkeypatch.setattr(source_youtube, "_yt_정보_가져오기", fake_yt_정보)
        monkeypatch.setattr(source_youtube, "_자막_텍스트_조립", fake_텍스트_조립)

        adapter = YoutubeTranscriptAdapter()
        text, source = await adapter.extract(
            raw_payload={"url": "https://youtu.be/abc"},
            source_id="src-1",
            captured_at=_이제(),
        )

        assert "자막 본문입니다" in text
        assert source.kind == SourceKind.YOUTUBE
        assert source.uri == "https://youtu.be/abc"

    async def test_자막_없으면_ValueError(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from second_brain.infrastructure import source_youtube

        monkeypatch.setattr(
            source_youtube,
            "_yt_정보_가져오기",
            lambda url: {"subtitles": {}, "automatic_captions": {}},
        )
        monkeypatch.setattr(source_youtube, "_자막_텍스트_조립", lambda info: "")

        adapter = YoutubeTranscriptAdapter()
        with pytest.raises(ValueError, match="자막"):
            await adapter.extract(
                raw_payload={"url": "https://youtu.be/no-subs"},
                source_id="src-1",
                captured_at=_이제(),
            )

    async def test_빈_URL은_ValueError(self) -> None:
        adapter = YoutubeTranscriptAdapter()
        with pytest.raises(ValueError, match="url"):
            await adapter.extract(
                raw_payload={"url": ""},
                source_id="src-1",
                captured_at=_이제(),
            )
