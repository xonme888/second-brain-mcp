"""YoutubeTranscriptAdapter — 유튜브 URL 에서 자막을 추출하는 SourceAdapterPort 구현.

yt-dlp 의 자막 추출 기능을 사용한다. 자동 생성된 자막(asr) 도 fallback 으로
받아들이며, 한국어 우선, 그 다음 영어 순으로 시도한다.

raw_payload 형태:
    {"url": "https://www.youtube.com/watch?v=..."}

yt-dlp 는 무거운 동기 라이브러리라 asyncio.to_thread 로 별도 스레드에서 실행한다.
"""

from __future__ import annotations

import asyncio
import re
from datetime import datetime
from typing import Any

import yt_dlp

from second_brain.domain.entities import Source, SourceKind


# yt-dlp 가 받아들이는 자막 언어 우선순위. 한국어 → 영어 순.
_LANG_PRIORITY = ["ko", "en"]


class YoutubeTranscriptAdapter:
    """SourceAdapterPort 를 만족하는 유튜브 자막 추출 어댑터.

    yt-dlp 가 받아들이는 모든 종류의 유튜브 URL (워치/쇼츠/플레이리스트 등) 을
    그대로 처리한다. 자막이 아예 없는 영상은 ValueError.
    """

    @property
    def supported_kind(self) -> SourceKind:
        return SourceKind.YOUTUBE

    async def extract(
        self,
        *,
        raw_payload: dict,
        source_id: str,
        captured_at: datetime,
    ) -> tuple[str, Source]:
        """URL 에서 자막을 추출한다.

        yt-dlp 는 동기/블로킹이라 asyncio.to_thread 로 격리해 호출한다 — 이벤트
        루프를 막지 않게.
        """
        url = str(raw_payload.get("url", "")).strip()
        if not url:
            raise ValueError("YoutubeTranscriptAdapter: raw_payload.url 이 비어 있습니다")

        # yt-dlp 는 GIL 친화적이지 않은 무거운 호출 — 별도 스레드에 격리
        info = await asyncio.to_thread(_yt_정보_가져오기, url)

        # 우선순위 언어로 자막 본문 가져오기
        text = await asyncio.to_thread(_자막_텍스트_조립, info)

        if not text.strip():
            raise ValueError(
                f"YoutubeTranscriptAdapter: 사용 가능한 자막을 찾지 못했습니다 ({url}). "
                f"한국어/영어 자막 또는 자동 생성 자막이 필요합니다."
            )

        source = Source(
            id=source_id,
            kind=SourceKind.YOUTUBE,
            uri=url,
            captured_at=captured_at,
        )
        return text.strip(), source


def _yt_정보_가져오기(url: str) -> dict[str, Any]:
    """yt-dlp 의 extract_info 로 영상 메타와 자막 후보를 가져온다.

    download=False 로 영상 본체는 다운로드하지 않는다. quiet 옵션으로 stdout
    오염도 방지.
    """
    ydl_opts = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": _LANG_PRIORITY,
        "subtitlesformat": "vtt",
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        return ydl.extract_info(url, download=False)


def _자막_텍스트_조립(info: dict[str, Any]) -> str:
    """yt-dlp 가 반환한 info dict 에서 자막 본문을 우선순위 언어로 골라 조립한다.

    info["subtitles"] 가 사람이 만든 자막, info["automatic_captions"] 가 자동
    생성. 사람 자막을 먼저 시도하고 없으면 자동 생성으로 폴백.
    """
    subs = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}

    for lang in _LANG_PRIORITY:
        for source_dict in (subs, auto):
            entries = source_dict.get(lang)
            if not entries:
                continue
            # entries 는 [{"url": ..., "ext": "vtt", ...}, ...]
            vtt_url = next(
                (e["url"] for e in entries if e.get("ext") == "vtt"),
                entries[0]["url"] if entries else None,
            )
            if vtt_url is None:
                continue

            text = _vtt_본문_가져오기(vtt_url)
            if text.strip():
                return text

    return ""


def _vtt_본문_가져오기(vtt_url: str) -> str:
    """VTT 자막 URL 을 다운로드해서 시간 코드를 제거하고 본문만 합친다."""
    import urllib.request

    with urllib.request.urlopen(vtt_url, timeout=15) as response:
        raw = response.read().decode("utf-8", errors="ignore")

    return _vtt_파싱(raw)


def _vtt_파싱(vtt_text: str) -> str:
    """WebVTT 형식에서 시간 표시줄과 메타를 제거하고 본문 텍스트만 합친다.

    WebVTT 는 다음과 같이 생겼다:
        WEBVTT

        00:00:01.000 --> 00:00:03.000
        첫 번째 자막 줄
        00:00:03.000 --> 00:00:05.000
        두 번째 줄
    """
    lines: list[str] = []
    for line in vtt_text.splitlines():
        stripped = line.strip()
        # 시간 코드 라인 제거 (00:00:01.000 --> 00:00:03.000)
        if "-->" in stripped:
            continue
        # WEBVTT 헤더, NOTE, STYLE 같은 메타 제거
        if stripped in ("", "WEBVTT") or stripped.startswith(("NOTE", "STYLE", "REGION")):
            continue
        # 자막 번호 (단순 정수) 제거
        if stripped.isdigit():
            continue
        # HTML 태그 제거 (간이)
        cleaned = re.sub(r"<[^>]+>", "", stripped)
        if cleaned:
            lines.append(cleaned)

    return " ".join(lines)
