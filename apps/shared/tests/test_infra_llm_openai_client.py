"""OpenAILLMClient 의 HTTP 호출과 응답 파싱 검증.

httpx.MockTransport 로 외부 호출을 가로채 결정적 응답을 만들어 테스트한다 —
실제 OpenAI API 키 / 네트워크 없이 어댑터 로직과 응답 파싱을 검증한다.
"""

from __future__ import annotations

import httpx
import pytest

from shared.infra_llm import (
    ExternalLLMClientPort,
    OpenAILLMClient,
    OpenAILLMSettings,
)


class Test_OpenAILLMClient:
    """OpenAI Chat Completions API 호출과 응답 파싱."""

    def test_Port_만족(self) -> None:
        client = OpenAILLMClient(
            api_key="sk-test",
            model_name="gpt-4o-mini",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
        )
        assert isinstance(client, ExternalLLMClientPort)

    async def test_정상_응답_파싱(self) -> None:
        # Given — OpenAI Chat Completions 표준 응답 구조 mock
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            captured["url"] = str(request.url)
            captured["headers"] = dict(request.headers)
            captured["body"] = _json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-test",
                    "object": "chat.completion",
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "확증편향에 대한 답변입니다.",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 8},
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = OpenAILLMClient(
                api_key="sk-openai-test",
                model_name="gpt-4o-mini",
                http_client=http,
            )

            # When
            text = await client.complete(prompt="확증편향에 대해 설명해줘", max_tokens=100)

        # Then — 응답 본문이 정확히 추출됨
        assert text == "확증편향에 대한 답변입니다."
        # 헤더 / 본문 검증
        assert captured["headers"]["authorization"] == "Bearer sk-openai-test"
        assert "chat/completions" in captured["url"]
        assert captured["body"]["model"] == "gpt-4o-mini"
        assert captured["body"]["max_tokens"] == 100
        assert captured["body"]["messages"][0]["role"] == "user"
        assert captured["body"]["messages"][0]["content"] == "확증편향에 대해 설명해줘"

    async def test_4xx_응답은_RuntimeError(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text='{"error": {"message": "invalid api key"}}')

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = OpenAILLMClient(
                api_key="bad-key", model_name="gpt-4o-mini", http_client=http
            )
            with pytest.raises(RuntimeError, match="401"):
                await client.complete(prompt="x", max_tokens=10)

    async def test_429_rate_limit도_RuntimeError(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, text="rate limited")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = OpenAILLMClient(
                api_key="sk", model_name="gpt-4o-mini", http_client=http
            )
            with pytest.raises(RuntimeError, match="429"):
                await client.complete(prompt="x", max_tokens=10)

    async def test_choices_없는_응답은_빈_문자열(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"choices": []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = OpenAILLMClient(
                api_key="sk", model_name="m", http_client=http
            )
            text = await client.complete(prompt="x", max_tokens=10)
            assert text == ""

    async def test_message_content_없는_응답은_빈_문자열(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"role": "assistant"}}  # content 누락
                    ]
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = OpenAILLMClient(
                api_key="sk", model_name="m", http_client=http
            )
            text = await client.complete(prompt="x", max_tokens=10)
            assert text == ""


class Test_OpenAILLMSettings:
    """env 접두사 SECONDBRAIN_OPENAI_ 로 LLM 모델과 한도를 받는다."""

    def test_정상_로딩(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SECONDBRAIN_OPENAI_API_KEY", "sk-test")
        monkeypatch.setenv("SECONDBRAIN_OPENAI_LLM_MODEL", "gpt-4o-mini")
        monkeypatch.setenv("SECONDBRAIN_OPENAI_DAILY_LIMIT", "500")

        settings = OpenAILLMSettings()

        assert settings.api_key == "sk-test"
        assert settings.llm_model == "gpt-4o-mini"
        assert settings.daily_limit == 500

    def test_기본값_적용(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SECONDBRAIN_OPENAI_API_KEY", "sk-test")
        monkeypatch.delenv("SECONDBRAIN_OPENAI_LLM_MODEL", raising=False)
        monkeypatch.delenv("SECONDBRAIN_OPENAI_DAILY_LIMIT", raising=False)

        settings = OpenAILLMSettings()

        assert settings.llm_model == "gpt-4o-mini"
        assert settings.daily_limit == 1000

    def test_OpenAIEmbeddingSettings와_동일_접두사_공존(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """같은 SECONDBRAIN_OPENAI_ 접두사를 두 클래스가 독립적으로 로딩한다."""
        from shared.infra_embedding import OpenAIEmbeddingSettings

        monkeypatch.setenv("SECONDBRAIN_OPENAI_API_KEY", "sk-test")
        monkeypatch.setenv("SECONDBRAIN_OPENAI_LLM_MODEL", "gpt-4o-mini")
        monkeypatch.setenv("SECONDBRAIN_OPENAI_EMBED_MODEL", "text-embedding-3-small")

        llm = OpenAILLMSettings()
        emb = OpenAIEmbeddingSettings()

        assert llm.api_key == emb.api_key == "sk-test"
        assert llm.llm_model == "gpt-4o-mini"
        assert emb.embed_model == "text-embedding-3-small"
