"""raw_client.py — 오케스트레이터를 외부에서 두드려 보기.

이 클라이언트가 보내는 한 번의 message/send 요청은 내부적으로
다음 두 외부 호출로 펼쳐진다:
- MCP: clock-server (stdio)
- A2A: memo-agent (HTTP, 포트 8001)

전제
====
- Lv4 memo-agent 가 8001 포트에 떠 있어야 한다.
- Lv5 orchestrator 가 8002 포트에 떠 있어야 한다.
"""

from __future__ import annotations

import asyncio
import json
import uuid

import httpx

ORCHESTRATOR_URL = "http://127.0.0.1:8002"


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def show_request(method: str, url: str, body: dict | None = None) -> None:
    print(f"\n>>> CLIENT → ORCHESTRATOR")
    print(f"{method} {url}")
    if body is not None:
        print(json.dumps(body, ensure_ascii=False, indent=2))


def show_response(response: httpx.Response) -> None:
    print(f"\n<<< ORCHESTRATOR → CLIENT")
    print(f"HTTP {response.status_code}")
    try:
        print(json.dumps(response.json(), ensure_ascii=False, indent=2))
    except Exception:
        print(response.text)


def jsonrpc(rid: int, method: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def msg(skill_args: dict) -> dict:
    return {
        "message": {
            "role": "user",
            "parts": [{"kind": "data", "data": skill_args}],
            "messageId": str(uuid.uuid4()),
            "kind": "message",
        }
    }


async def main() -> None:
    async with httpx.AsyncClient(timeout=60.0) as client:
        # STEP 1. Agent Card — 오케스트레이터의 명함 확인
        section("STEP 1. 오케스트레이터 Agent Card")
        url = f"{ORCHESTRATOR_URL}/.well-known/agent-card.json"
        show_request("GET", url)
        r = await client.get(url)
        show_response(r)

        # STEP 2. add_dated_memo — 한 호출이 내부에서 MCP+A2A 둘 다 트리거
        section("STEP 2. add_dated_memo — MCP(clock) + A2A(memo-agent) 결합")
        body = jsonrpc(1, "message/send", msg({
            "skill": "add_dated_memo",
            "text": "Lv5 오케스트레이터에서 호출",
        }))
        show_request("POST", ORCHESTRATOR_URL + "/", body)
        r = await client.post(ORCHESTRATOR_URL + "/", json=body)
        show_response(r)

        # STEP 3. summary — A2A(list_memos) + MCP(get_now) 결합
        section("STEP 3. summary — A2A(list_memos) + MCP(get_now) 결합")
        body = jsonrpc(2, "message/send", msg({"skill": "summary"}))
        show_request("POST", ORCHESTRATOR_URL + "/", body)
        r = await client.post(ORCHESTRATOR_URL + "/", json=body)
        show_response(r)


if __name__ == "__main__":
    asyncio.run(main())
