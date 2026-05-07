"""테스트 더블 — 결정적 가짜 임베더.

같은 텍스트가 들어오면 같은 벡터가 나오도록 텍스트 해시를 시드로 사용한다.
이 결정성은 vector-search 결과의 안정성을 단언하는 통합 테스트의 기반이다.
"""

from __future__ import annotations

import hashlib

from shared.domain.values import Vector


def _문자열_시드_벡터(text: str, dim: int) -> Vector:
    """텍스트의 SHA256 해시를 dim 길이의 [0, 1) 부동소수 벡터로 펴낸다.

    가짜 임베딩의 핵심은 결정성과 충돌 회피다 — 같은 텍스트는 같은 벡터,
    다른 텍스트는 거의 확률 없이 같은 벡터가 나오지 않으면 충분하다. 실제
    의미적 유사도는 후속 단계의 진짜 임베더에서 다룬다.
    """
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    # SHA256 32바이트를 dim 만큼 잘라 [-0.5, 0.5) 범위로 매핑한다 — 양수만으로
    # 구성되면 코사인 유사도가 항상 양수가 되어 "다른 텍스트도 비슷해 보이는"
    # 결과가 나오므로, 부호 다양성을 만들어 진짜 임베더의 분포에 가깝게 한다.
    values = tuple((digest[i % len(digest)] / 256.0) - 0.5 for i in range(dim))
    return Vector(values=values)


class FakeExternalEmbedder:
    """ExternalEmbedderPort 를 만족하는 결정적 가짜 외부 임베더."""

    def __init__(self, *, model_name: str, dim: int) -> None:
        self._model_name = model_name
        self._dim = dim
        self.call_count = 0

    @property
    def model_name(self) -> str:
        return self._model_name

    async def embed_text(self, *, text: str) -> Vector:
        """호출 카운트를 늘리고 텍스트 시드 벡터를 돌려준다."""
        self.call_count += 1
        return _문자열_시드_벡터(text, self._dim)


class FakeLocalEmbedder:
    """LocalEmbedderPort 를 만족하는 결정적 가짜 로컬 임베더."""

    def __init__(self, *, model_name: str, dim: int) -> None:
        self._model_name = model_name
        self._dim = dim
        self.call_count = 0

    @property
    def model_name(self) -> str:
        return self._model_name

    async def embed_text(self, *, text: str) -> Vector:
        self.call_count += 1
        return _문자열_시드_벡터(text, self._dim)
