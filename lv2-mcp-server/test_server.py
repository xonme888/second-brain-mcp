"""메모장 MCP 서버의 도구 함수 테스트.

이 테스트는 MCP 프로토콜(stdio JSON-RPC)을 거치지 않고
도구 함수를 파이썬에서 직접 호출해 비즈니스 로직만 검증합니다.

각 테스트는 임시 디렉토리를 저장 경로로 쓰므로 서로 영향을 주지 않습니다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import server


@pytest.fixture(autouse=True)
def 임시_저장소(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """모든 테스트가 자동으로 받는 격리된 임시 저장소.

    server.STORE_PATH 를 임시 경로로 바꿔 테스트 간 데이터가 섞이지 않게 합니다.
    """
    store = tmp_path / "memos.json"
    monkeypatch.setattr(server, "STORE_PATH", store)
    return store


def test_메모를_추가하면_id와_생성시각이_부여된다(임시_저장소: Path) -> None:
    # Given: 빈 저장소
    # When: 메모 한 건을 추가
    result = server.add_memo("첫 메모")

    # Then: id 는 1 이고 content/created_at 가 채워져 있다
    assert result["id"] == 1
    assert result["content"] == "첫 메모"
    assert result["created_at"]  # ISO 8601 문자열이 비어있지 않다

    # 디스크에도 한 건이 저장되어 있다
    saved = json.loads(임시_저장소.read_text(encoding="utf-8"))
    assert len(saved) == 1
    assert saved[0]["content"] == "첫 메모"


def test_메모를_여러_건_추가하면_id가_순차적으로_증가한다() -> None:
    # When
    a = server.add_memo("첫")
    b = server.add_memo("둘")
    c = server.add_memo("셋")

    # Then
    assert [a["id"], b["id"], c["id"]] == [1, 2, 3]


def test_메모_목록은_최신순으로_반환된다() -> None:
    # Given: 세 건을 차례로 추가
    server.add_memo("가장 오래된 것")
    server.add_memo("중간")
    server.add_memo("가장 새것")

    # When
    listed = server.list_memos()

    # Then: id 가 큰 (=최근에 만든) 메모가 먼저 나온다
    assert [m["content"] for m in listed] == ["가장 새것", "중간", "가장 오래된 것"]


def test_메모를_삭제하면_목록에서_사라진다() -> None:
    # Given
    a = server.add_memo("지울 것")
    server.add_memo("남길 것")

    # When
    result = server.delete_memo(a["id"])

    # Then
    assert result == {"deleted": 1, "remaining": 1}
    listed = server.list_memos()
    assert [m["content"] for m in listed] == ["남길 것"]


def test_없는_id를_삭제해도_에러없이_deleted_0으로_응답한다() -> None:
    # Given: 빈 저장소
    # When
    result = server.delete_memo(999)

    # Then
    assert result == {"deleted": 0, "remaining": 0}


def test_빈_저장소에서_list는_빈_리스트를_돌려준다() -> None:
    # When
    listed = server.list_memos()

    # Then
    assert listed == []
