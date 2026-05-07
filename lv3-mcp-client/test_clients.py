"""test_clients.py — Lv3 클라이언트 통합 테스트.

실제 Lv2 서버 프로세스를 띄워서 SDK 클라이언트가 프로토콜을 제대로
수행하는지 검증한다.

부수효과(메모 추가/삭제) 는 사용자 데이터를 오염시키므로 검증하지 않는다.
프로토콜 레벨 — 핸드셰이크와 도구 디스커버리 — 만 확인한다.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_DIR = Path(__file__).resolve().parent.parent / "lv2-mcp-server"


@pytest.fixture
def 서버_파라미터() -> StdioServerParameters:
    """Lv2 서버를 띄우기 위한 파라미터."""
    return StdioServerParameters(
        command="uv",
        args=["--directory", str(SERVER_DIR), "run", "python", "server.py"],
    )


async def test_초기화_핸드셰이크가_성공하면_서버_이름이_memo_server다(
    서버_파라미터: StdioServerParameters,
) -> None:
    # When
    async with stdio_client(서버_파라미터) as (read, write):
        async with ClientSession(read, write) as session:
            init_result = await session.initialize()

    # Then
    assert init_result.serverInfo.name == "memo-server"


async def test_도구_목록은_add_list_delete_세_개를_노출한다(
    서버_파라미터: StdioServerParameters,
) -> None:
    # When
    async with stdio_client(서버_파라미터) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()

    # Then
    names = {t.name for t in tools.tools}
    assert names == {"add_memo", "list_memos", "delete_memo"}


async def test_각_도구는_한국어_설명을_가진다(
    서버_파라미터: StdioServerParameters,
) -> None:
    # When
    async with stdio_client(서버_파라미터) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()

    # Then: docstring 의 첫 줄이 한국어 설명으로 들어가 있다
    for tool in tools.tools:
        assert tool.description, f"{tool.name} 도구에 설명이 없다"
        assert "메모" in tool.description, f"{tool.name} 설명이 한국어가 아니다"


async def test_add_memo_도구의_inputSchema는_content_문자열_필드를_요구한다(
    서버_파라미터: StdioServerParameters,
) -> None:
    # When
    async with stdio_client(서버_파라미터) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()

    # Then
    add_memo = next(t for t in tools.tools if t.name == "add_memo")
    schema = add_memo.inputSchema
    assert "content" in schema["properties"]
    assert schema["properties"]["content"]["type"] == "string"
    assert "content" in schema["required"]
