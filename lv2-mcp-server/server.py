"""메모장 MCP 서버.

이 파일은 MCP(Model Context Protocol) 서버 한 개입니다.
Claude Desktop, Claude Code 같은 MCP 클라이언트가 이 서버에 붙으면
'메모 추가/조회/삭제' 도구를 호출할 수 있습니다.

이 서버가 하는 일:
1. stdin/stdout 으로 JSON-RPC 메시지를 주고받는다 (stdio transport).
2. 클라이언트가 tools/list 를 보내면 어떤 도구가 있는지 알려준다.
3. 클라이언트가 tools/call 을 보내면 해당 도구 함수를 실행해 결과를 돌려준다.

저장소: ~/.memo-server/memos.json (사용자 홈 아래 JSON 파일).
이 파일은 처음 메모를 저장할 때 자동으로 만들어집니다.

실행:
    uv run mcp dev server.py    # MCP Inspector(웹 UI)로 직접 호출 테스트
    uv run python server.py     # stdio 서버로 그냥 실행
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from mcp.server.fastmcp import FastMCP

# 메모를 저장할 JSON 파일 경로. 테스트는 monkeypatch 로 이 변수를 바꿉니다.
STORE_PATH = Path.home() / ".memo-server" / "memos.json"


@dataclass
class Memo:
    """저장된 메모 한 건."""

    id: int
    content: str
    created_at: str  # ISO 8601 문자열


# ---------------------------------------------------------------------------
# 저장소 — 파일 입출력. 비즈니스 로직은 여기에 두지 않습니다.
# ---------------------------------------------------------------------------


def _load() -> list[Memo]:
    """디스크에서 메모 목록을 읽어옵니다. 파일이 없으면 빈 목록을 돌려줍니다."""
    if not STORE_PATH.exists():
        return []
    raw = json.loads(STORE_PATH.read_text(encoding="utf-8"))
    return [Memo(**item) for item in raw]


def _save(memos: list[Memo]) -> None:
    """메모 목록을 디스크에 통째로 다시 씁니다 (학습용 단순화)."""
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORE_PATH.write_text(
        json.dumps([asdict(m) for m in memos], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _next_id(memos: list[Memo]) -> int:
    """다음 메모 id 를 정합니다. 가장 큰 id + 1, 비어있으면 1."""
    return max((m.id for m in memos), default=0) + 1


# ---------------------------------------------------------------------------
# MCP 도구 — 클라이언트가 호출할 수 있는 함수들.
# 각 함수의 docstring 이 클라이언트(LLM)에게 보이는 도구 설명이 됩니다.
# 그래서 docstring 은 "사용자(LLM) 시점"에서 한국어로 명확하게 씁니다.
# ---------------------------------------------------------------------------

mcp = FastMCP("memo-server")


@mcp.tool()
def add_memo(content: str) -> dict:
    """메모를 한 건 저장합니다.

    Args:
        content: 메모 본문. 한국어/영어 모두 가능.

    Returns:
        방금 저장된 메모의 id, content, created_at.
    """
    memos = _load()
    memo = Memo(
        id=_next_id(memos),
        content=content,
        created_at=datetime.now().isoformat(timespec="seconds"),
    )
    memos.append(memo)
    _save(memos)
    return asdict(memo)


@mcp.tool()
def list_memos() -> list[dict]:
    """저장된 모든 메모를 최신순(id 내림차순)으로 돌려줍니다."""
    memos = _load()
    return [asdict(m) for m in sorted(memos, key=lambda x: x.id, reverse=True)]


@mcp.tool()
def delete_memo(memo_id: int) -> dict:
    """memo_id 에 해당하는 메모를 삭제합니다.

    없는 id 를 지정해도 에러는 나지 않고 deleted=0 으로 응답합니다.

    Returns:
        deleted: 실제로 삭제된 건수 (0 또는 1).
        remaining: 삭제 후 남아있는 메모 개수.
    """
    memos = _load()
    before = len(memos)
    memos = [m for m in memos if m.id != memo_id]
    deleted = before - len(memos)
    _save(memos)
    return {"deleted": deleted, "remaining": len(memos)}


# ---------------------------------------------------------------------------
# 진입점 — stdio 로 서버 시작.
# ---------------------------------------------------------------------------


def main() -> None:
    """stdio MCP 서버를 시작합니다. 클라이언트가 종료할 때까지 블록됩니다."""
    mcp.run()


if __name__ == "__main__":
    main()
