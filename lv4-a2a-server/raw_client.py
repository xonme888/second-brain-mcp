"""raw_client.py — A2A 프로토콜을 SDK 없이 손으로.

목적
====
A2A 가 결국 HTTP + JSON-RPC 2.0 + Agent Card 라는 사실을 직접 본다.
Lv3 raw_client.py (MCP/stdio) 와 옆에 두고 비교하면 골격이 같음을 알 수 있다.

전제
====
다른 터미널에서 `uv run python agent.py` 로 에이전트가 떠 있어야 한다.
기본 포트: 8001.
"""

from __future__ import annotations

import asyncio
import json
import uuid

import httpx

AGENT_URL = "http://localhost:8001"


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def show_request(method: str, url: str, body: dict | None = None) -> None:
    print(f"\n>>> CLIENT → AGENT")
    print(f"{method} {url}")
    if body is not None:
        print(json.dumps(body, ensure_ascii=False, indent=2))


def show_response(response: httpx.Response) -> None:
    print(f"\n<<< AGENT → CLIENT")
    print(f"HTTP {response.status_code}")
    try:
        print(json.dumps(response.json(), ensure_ascii=False, indent=2))
    except Exception:
        print(response.text)


def jsonrpc(rid: int, method: str, params: dict) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def user_message_with_skill(skill_args: dict) -> dict:
    """A2A Message 객체. parts[0] 은 DataPart 로 skill 요청을 담는다."""
    return {
        "message": {
            "role": "user",
            "parts": [{"kind": "data", "data": skill_args}],
            "messageId": str(uuid.uuid4()),
            "kind": "message",
        }
    }


async def main() -> None:
    async with httpx.AsyncClient(timeout=30.0) as client:
        # STEP 1. Agent Card 디스커버리 — 이 에이전트가 누구인지, 어떤 skill 이 있는지
        section("STEP 1. Agent Card 디스커버리 (GET /.well-known/agent-card.json)")
        url = f"{AGENT_URL}/.well-known/agent-card.json"
        show_request("GET", url)
        r = await client.get(url)
        show_response(r)

        # STEP 2. message/send — add_memo skill
        section("STEP 2. message/send (skill=add_memo) — 메모 추가 요청")
        body = jsonrpc(1, "message/send", user_message_with_skill({
            "skill": "add_memo",
            "content": "Lv4 A2A 첫 호출",
        }))
        show_request("POST", AGENT_URL + "/", body)
        r = await client.post(AGENT_URL + "/", json=body)
        show_response(r)
        task_id = r.json()["result"]["id"]

        # STEP 3. tasks/get — 방금 만든 작업 다시 조회
        section("STEP 3. tasks/get — 작업 상태 다시 조회")
        body = jsonrpc(2, "tasks/get", {"id": task_id})
        show_request("POST", AGENT_URL + "/", body)
        r = await client.post(AGENT_URL + "/", json=body)
        show_response(r)

        # STEP 4. message/send — list_memos skill
        section("STEP 4. message/send (skill=list_memos) — 메모 전체 조회")
        body = jsonrpc(3, "message/send", user_message_with_skill({"skill": "list_memos"}))
        show_request("POST", AGENT_URL + "/", body)
        r = await client.post(AGENT_URL + "/", json=body)
        show_response(r)

        # STEP 5. message/send — 일부러 잘못된 skill 호출 (failed task 보기)
        section("STEP 5. 잘못된 skill — failed Task 응답 확인")
        body = jsonrpc(4, "message/send", user_message_with_skill({"skill": "nonexistent"}))
        show_request("POST", AGENT_URL + "/", body)
        r = await client.post(AGENT_URL + "/", json=body)
        show_response(r)

        # STEP 6. 알 수 없는 method — JSON-RPC -32601 에러
        section("STEP 6. 알 수 없는 method — JSON-RPC 표준 에러 -32601")
        body = jsonrpc(5, "unknown/method", {})
        show_request("POST", AGENT_URL + "/", body)
        r = await client.post(AGENT_URL + "/", json=body)
        show_response(r)


if __name__ == "__main__":
    asyncio.run(main())
