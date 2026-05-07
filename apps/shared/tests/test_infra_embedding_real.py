"""실제 임베딩 어댑터(OpenAI / Ollama) 의 HTTP 호출과 응답 파싱 검증."""

from __future__ import annotations

import httpx
import pytest

from shared.infra_embedding import (
    ExternalEmbedderPort,
    LocalEmbedderPort,
    OllamaEmbedder,
    OpenAIEmbedder,
)


class Test_OpenAIEmbedder:
    """OpenAI 임베딩 API 호출과 응답 파싱."""

    def test_Port_만족(self) -> None:
        emb = OpenAIEmbedder(
            api_key="sk-test",
            model_name="text-embedding-3-small",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
        )
        assert isinstance(emb, ExternalEmbedderPort)

    async def test_정상_응답_파싱(self) -> None:
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            captured["body"] = _json.loads(request.content)
            captured["headers"] = dict(request.headers)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"embedding": [0.1, 0.2, 0.3, 0.4], "index": 0}
                    ],
                    "model": "text-embedding-3-small",
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            emb = OpenAIEmbedder(
                api_key="sk-test",
                model_name="text-embedding-3-small",
                http_client=http,
            )
            v = await emb.embed_text(text="공개 텍스트")

        assert v.dim == 4
        assert v.values == (0.1, 0.2, 0.3, 0.4)
        assert captured["headers"]["authorization"] == "Bearer sk-test"
        assert captured["body"]["model"] == "text-embedding-3-small"

    async def test_빈_data_응답은_RuntimeError(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"data": []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            emb = OpenAIEmbedder(
                api_key="sk", model_name="m", http_client=http
            )
            with pytest.raises(RuntimeError, match="data"):
                await emb.embed_text(text="x")

    async def test_4xx_응답_명확한_에러(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, text="rate limited")

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            emb = OpenAIEmbedder(
                api_key="sk", model_name="m", http_client=http
            )
            with pytest.raises(RuntimeError, match="429"):
                await emb.embed_text(text="x")


class Test_OllamaEmbedder:
    """Ollama /api/embeddings 호출과 응답 파싱."""

    def test_Port_만족(self) -> None:
        emb = OllamaEmbedder(
            base_url="http://localhost:11434",
            model_name="mxbai-embed-large",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))),
        )
        assert isinstance(emb, LocalEmbedderPort)

    async def test_정상_응답_파싱(self) -> None:
        captured: dict = {}

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            captured["url"] = str(request.url)
            captured["body"] = _json.loads(request.content)
            return httpx.Response(
                200, json={"embedding": [0.5, 0.4, 0.3]}
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            emb = OllamaEmbedder(
                base_url="http://localhost:11434",
                model_name="mxbai-embed-large",
                http_client=http,
            )
            v = await emb.embed_text(text="비공개 텍스트")

        assert v.dim == 3
        assert v.values == (0.5, 0.4, 0.3)
        assert "/api/embeddings" in captured["url"]
        assert captured["body"]["model"] == "mxbai-embed-large"
        assert captured["body"]["prompt"] == "비공개 텍스트"

    async def test_빈_embedding은_명확한_에러(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"embedding": []})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            emb = OllamaEmbedder(
                base_url="http://localhost:11434",
                model_name="x",
                http_client=http,
            )
            with pytest.raises(RuntimeError, match="embedding"):
                await emb.embed_text(text="x")
