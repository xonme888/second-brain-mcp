"""sdk_client.py — 공식 mcp SDK 로 같은 일을 우아하게.

raw_client.py 와 비교해서 보세요.
SDK 는 다음을 알아서 처리합니다:
- 핸드셰이크(initialize → initialized)
- 메시지 id 부여와 매칭
- async context manager 로 리소스 정리
- pydantic 모델로 응답 파싱

이 파일은 70줄도 안 됩니다. raw_client.py 와 같은 시나리오를 수행합니다.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_DIR = Path(__file__).resolve().parent.parent / "lv2-mcp-server"

server_params = StdioServerParameters(
    command="uv",
    args=["--directory", str(SERVER_DIR), "run", "python", "server.py"],
)


async def main() -> None:
    print("=" * 70)
    print("SDK 클라이언트 시작 — Lv2 memo-server 에 stdio 로 연결")
    print("=" * 70)

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            # 1. 핸드셰이크 — SDK 가 initialize + initialized 를 한 번에
            init_result = await session.initialize()
            print(f"\n[연결됨] 서버: {init_result.serverInfo.name} "
                  f"v{init_result.serverInfo.version}")

            # 2. 도구 목록
            tools_result = await session.list_tools()
            print(f"\n[도구 {len(tools_result.tools)}개]")
            for tool in tools_result.tools:
                first_line = (tool.description or "").splitlines()[0]
                print(f"  - {tool.name}: {first_line}")

            # 3. add_memo 호출
            print("\n[add_memo 호출]")
            add_result = await session.call_tool(
                "add_memo",
                {"content": "Lv3 SDK 클라이언트에서 호출한 메모"},
            )
            for block in add_result.content:
                if hasattr(block, "text"):
                    print(f"  결과: {block.text}")

            # 4. list_memos 호출
            print("\n[list_memos 호출]")
            list_result = await session.call_tool("list_memos", {})
            for block in list_result.content:
                if hasattr(block, "text"):
                    print(f"  결과: {block.text}")

    print("\n" + "=" * 70)
    print("연결 정상 종료")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
