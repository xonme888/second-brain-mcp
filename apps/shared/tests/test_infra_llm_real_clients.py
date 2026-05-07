"""실제 LLM 클라이언트(Anthropic / Ollama) 의 HTTP 호출 동작을 mock 으로 검증한다.

httpx.MockTransport 로 외부 호출을 가로채 결정적으로 응답을 만들어 테스트한다 —
실제 네트워크 / API 키 / Ollama 서버 없이 어댑터 로직과 응답 파싱을 검증.
"""

from __future__ import annotations

import httpx
import pytest

from shared.infra_llm import (
    AnthropicLLMClient,
    ExternalLLMClientPort,
    LocalLLMClientPort,
    OllamaLLMClient,
)


# ---------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------


class Test_AnthropicLLMClient:
    """Anthropic Messages API 호출과 응답 파싱."""

    def test_Port_만족(self) -> None:
        client = AnthropicLLMClient(
            api_key="sk-test",
            model_name="claude-haiku-4-5-20251001",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
        )
        assert isinstance(client, ExternalLLMClientPort)

    async def test_정상_응답_파싱(self) -> None:
        # Given — Anthropic 표준 응답 구조를 흉내낸 mock
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["headers"] = dict(request.headers)
            return httpx.Response(
                200,
                json={
                    "content": [{"type": "text", "text": "안녕하세요, 사용자님."}],
                    "stop_reason": "end_turn",
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = AnthropicLLMClient(
                api_key="sk-ant-test",
                model_name="claude-haiku-4-5-20251001",
                http_client=http,
            )

            # When
            text = await client.complete(prompt="안녕", max_tokens=100)

        # Then
        assert text == "안녕하세요, 사용자님."
        # 헤더가 표준 Anthropic 형식으로 들어갔는지 확인
        assert captured["headers"]["x-api-key"] == "sk-ant-test"
        assert captured["headers"]["anthropic-version"] == "2023-06-01"
        assert "messages" in captured["url"]

    async def test_4xx_응답은_RuntimeError(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text='{"error": "invalid api key"}')

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = AnthropicLLMClient(
                api_key="bad", model_name="claude-x", http_client=http
            )
            with pytest.raises(RuntimeError, match="401"):
                await client.complete(prompt="x", max_tokens=10)

    async def test_text_블록_없는_응답은_빈_문자열(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json={"content": [{"type": "tool_use", "id": "x"}]}
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = AnthropicLLMClient(
                api_key="sk", model_name="m", http_client=http
            )
            text = await client.complete(prompt="x", max_tokens=10)
            assert text == ""


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------


class Test_OllamaLLMClient:
    """Ollama /api/generate 호출과 응답 파싱."""

    def test_Port_만족(self) -> None:
        client = OllamaLLMClient(
            base_url="http://localhost:11434",
            model_name="llama3.2:3b",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
        )
        assert isinstance(client, LocalLLMClientPort)

    async def test_정상_응답_파싱(self) -> None:
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            captured["url"] = str(request.url)
            captured["body"] = _json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "response": "로컬 모델이 생성한 답변",
                    "done": True,
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = OllamaLLMClient(
                base_url="http://localhost:11434",
                model_name="llama3.2:3b",
                http_client=http,
            )
            text = await client.complete(prompt="질문", max_tokens=128)

        assert text == "로컬 모델이 생성한 답변"
        assert "/api/generate" in captured["url"]
        assert captured["body"]["model"] == "llama3.2:3b"
        assert captured["body"]["stream"] is False
        assert captured["body"]["options"]["num_predict"] == 128

    async def test_트레일링_슬래시_정규화(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"response": "ok"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            # base_url 끝에 불필요한 / 가 있어도 정상 동작
            client = OllamaLLMClient(
                base_url="http://localhost:11434/",
                model_name="llama3.2:3b",
                http_client=http,
            )
            text = await client.complete(prompt="x", max_tokens=10)
            assert text == "ok"

    async def test_5xx_응답은_명확한_에러(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="model not loaded")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = OllamaLLMClient(
                base_url="http://localhost:11434",
                model_name="llama3.2:3b",
                http_client=http,
            )
            with pytest.raises(RuntimeError, match="503"):
                await client.complete(prompt="x", max_tokens=10)
