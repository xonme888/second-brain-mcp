"""clock_server.py — 작은 MCP 도구 서버 (시계).

오케스트레이터가 '오늘 날짜', '현재 시각' 이 필요할 때 부르는 내부 도구.
Lv2 memo-server 와 똑같은 패턴이다 — FastMCP + @tool 함수.

이 서버가 따로 존재하는 이유: 오케스트레이터가 MCP 클라이언트로서
실제로 stdio 채널을 열어 도구를 호출하는 모습을 보여주기 위함.
파이썬 datetime 을 직접 부르면 MCP 학습이 되지 않으니 일부러 분리했다.
"""

from __future__ import annotations

from datetime import datetime, timezone

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("clock-server")


@mcp.tool()
def get_today() -> dict:
    """오늘 날짜를 YYYY-MM-DD 형식으로 돌려준다 (UTC 기준)."""
    return {"today": datetime.now(timezone.utc).strftime("%Y-%m-%d")}


@mcp.tool()
def get_now() -> dict:
    """현재 시각을 ISO 8601 형식으로 돌려준다 (UTC 기준)."""
    return {"now": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
