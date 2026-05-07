"""A2AToMcpBridge — A2A 에이전트의 skill 들을 MCP tool 로 노출하기 위한 브릿지.

한 인스턴스가 한 A2A 에이전트를 책임진다. 여러 에이전트(예: capture +
recall) 를 노출하려면 인스턴스를 여러 개 만들어 도메인 facade 모듈에서
관리한다.

테스트 친화성을 위해 HTTP 클라이언트는 외부에서 주입받는다. 동기(FastAPI
TestClient)와 비동기(httpx.AsyncClient) 둘 다 지원한다 — `_call_get` /
`_call_post` 가 반환값이 awaitable 이면 await 처리한다. 운영에서는
httpx.AsyncClient 를 lifespan 으로 관리한다.
"""

from __future__ import annotations

import inspect
import uuid
from typing import Any, Protocol


class _HttpClientLike(Protocol):
    """get/post 메서드만 가지면 되는 가벼운 HTTP 클라이언트 추상화.

    httpx.Client / httpx.AsyncClient / FastAPI TestClient 모두 호환된다.
    이 추상화는 테스트에서 실제 네트워크 없이 브릿지를 검증하기 위함이다.
    """

    def get(self, url: str) -> Any: ...

    def post(self, url: str, json: dict[str, Any] | None = ...) -> Any: ...


class A2ABridgeError(RuntimeError):
    """브릿지가 A2A 호출에서 실패를 받았거나 변환에 실패했음을 알린다."""


class A2AToMcpBridge:
    """A2A 에이전트의 skills 를 MCP tool 로 자동 변환해 노출하는 브릿지 엔진.

    사용 패턴:
        bridge = A2AToMcpBridge(settings=..., http_client=httpx.AsyncClient())
        await bridge.discover()
        # 이제 bridge.discovered_skill_ids() 가 등록 가능한 tool 목록.
        # 도메인 facade 가 각 skill 을 FastMCP 의 tool 로 등록하면서
        # bridge.invoke_tool(tool_name=..., arguments=...) 로 위임한다.

    이 엔진 자체는 FastMCP 를 직접 import 하지 않는다 — MCP 서버 등록은
    도메인 facade 가 책임진다. 그래서 이 엔진은 MCP 없이도 단위 테스트가
    가능하다.
    """

    def __init__(
        self,
        *,
        settings: "BridgeSettings",  # noqa: F821 — 동일 패키지 import 회피용 forward ref
        http_client: _HttpClientLike,
    ) -> None:
        """설정과 HTTP 클라이언트를 받아 브릿지를 구성한다.

        클라이언트는 외부에서 lifespan 으로 관리되므로 이 클래스는 close 책임이
        없다. 테스트는 FastAPI TestClient 를, 운영은 httpx.AsyncClient 를 주입.
        """
        self._settings = settings
        self._http = http_client
        self._discovered_skills: dict[str, dict[str, Any]] = {}

    async def _call_get(self, url: str) -> Any:
        """동기/비동기 클라이언트 둘 다 지원하는 GET 호출.

        반환값이 awaitable 이면(httpx.AsyncClient 의 경우) await 해서 실제
        Response 를 얻는다. 그렇지 않으면(FastAPI TestClient 의 경우) 그대로
        반환값이 Response.
        """
        result = self._http.get(url)
        if inspect.isawaitable(result):
            return await result
        return result

    async def _call_post(self, url: str, json: dict[str, Any]) -> Any:
        """동기/비동기 클라이언트 둘 다 지원하는 POST 호출."""
        result = self._http.post(url, json=json)
        if inspect.isawaitable(result):
            return await result
        return result

    async def discover(self) -> None:
        """대상 에이전트의 AgentCard 를 가져와 skill 목록을 캐시에 적재한다.

        성공하면 discovered_skill_ids() 가 비어 있지 않은 set 을 돌려준다.
        실패하면 A2ABridgeError 가 발생하며, 이 시점에 잡지 않으면 facade
        시작 자체가 실패해야 한다 — skill 목록 없이 tool 등록을 시도하면
        잘못된 정적 상태가 박힌다.
        """
        url = self._settings.agent_url.rstrip("/") + "/.well-known/agent-card.json"
        try:
            response = await self._call_get(url)
        except Exception as exc:
            raise A2ABridgeError(
                f"AgentCard 가져오기 실패: {url} ({type(exc).__name__}: {exc})"
            ) from exc

        if response.status_code != 200:
            raise A2ABridgeError(
                f"AgentCard 가져오기 실패: {url} (status={response.status_code})"
            )

        card = response.json()
        skills = card.get("skills", [])
        self._discovered_skills = {s["id"]: s for s in skills}

    def discovered_skill_ids(self) -> list[str]:
        """디스커버리로 가져온 skill id 목록을 돌려준다 (등록되지 않은 채라면 빈 리스트)."""
        return list(self._discovered_skills.keys())

    def get_skill_meta(self, skill_id: str) -> dict[str, Any] | None:
        """주어진 skill 의 메타(name/description/examples 등) 를 돌려준다.

        도메인 facade 가 MCP tool 등록 시 description 으로 사용한다. None 이면
        디스커버리되지 않은 skill 이라는 뜻.
        """
        return self._discovered_skills.get(skill_id)

    async def invoke_tool(
        self, *, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        """MCP tool 호출을 받아 A2A message/send 로 변환해 보내고 결과를 돌려준다.

        - tool_name 은 사전에 discover() 로 확인된 skill_id 여야 한다.
        - arguments 의 sensitivity 키는 force_public_sensitivity 옵션에 따라
          public 으로 강제될 수 있다.
        - A2A Task 가 failed 상태로 오면 A2ABridgeError 로 변환한다.
        - 응답의 마지막 agent 메시지에서 첫 DataPart 의 data 를 dict 로 돌려준다.
        """
        if tool_name not in self._discovered_skills:
            raise A2ABridgeError(
                f"등록되지 않은 tool: {tool_name}. discover() 결과: "
                f"{self.discovered_skill_ids()}"
            )

        # sensitivity 강제 — Claude Code 같은 외부 클라이언트 경유 시 안전 정책.
        # arguments 자체를 변형하지 않고 새 dict 를 만든다 (호출자 입력 보호).
        outgoing_arguments = dict(arguments)
        if self._settings.force_public_sensitivity:
            outgoing_arguments["sensitivity"] = "public"

        message_id = str(uuid.uuid4())
        rpc_body = {
            "jsonrpc": "2.0",
            "id": message_id,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [
                        {
                            "kind": "data",
                            "data": {"skill": tool_name, **outgoing_arguments},
                        }
                    ],
                    "messageId": message_id,
                    "kind": "message",
                }
            },
        }

        endpoint = self._settings.agent_url.rstrip("/") + "/"
        try:
            response = await self._call_post(endpoint, json=rpc_body)
        except Exception as exc:
            raise A2ABridgeError(
                f"A2A 호출 실패: {endpoint} ({type(exc).__name__}: {exc})"
            ) from exc

        if response.status_code != 200:
            raise A2ABridgeError(
                f"A2A 호출 실패: {endpoint} (status={response.status_code})"
            )

        body = response.json()

        if "error" in body:
            err = body["error"]
            raise A2ABridgeError(
                f"A2A 에러: code={err.get('code')} message={err.get('message')}"
            )

        task = body.get("result", {})
        state = task.get("status", {}).get("state")
        if state == "failed":
            # 실패 메시지의 텍스트 추출
            history = task.get("history", [])
            agent_msg = history[-1] if history else {}
            text_parts = [
                p.get("text", "")
                for p in agent_msg.get("parts", [])
                if p.get("kind") == "text"
            ]
            reason = " ".join(t for t in text_parts if t) or "원인 미상"
            raise A2ABridgeError(f"Task failed: {reason}")

        # 응답 메시지의 첫 DataPart 에서 결과를 꺼낸다
        history = task.get("history", [])
        agent_msg = history[-1] if history else {}
        for part in agent_msg.get("parts", []):
            if part.get("kind") == "data" and isinstance(part.get("data"), dict):
                return part["data"]

        # DataPart 없이 끝났으면 빈 dict
        return {}


# 순환 import 방지용 forward 정의 — 실제 사용 시 settings 모듈을 통해 들어옴
from shared.infra_mcp_facade.settings import BridgeSettings  # noqa: E402,F401
