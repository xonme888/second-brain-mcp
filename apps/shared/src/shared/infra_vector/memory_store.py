"""InMemoryVectorStore — VectorStorePort 의 결정적 인메모리 구현.

통합 테스트용 1차 구현이며 운영용은 같은 Port 를 만족하는 Chroma 어댑터로
교체된다. sensitivity 별 컬렉션 분리, 코사인 유사도, top-k 정렬을 모두 직접
구현해 외부 의존을 만들지 않는다 — 본 프로젝트의 가짜 어댑터는 항상 결정적이며
호스트 외부 자원에 의존하지 않는다는 원칙을 따른다.

코사인 유사도는 표준 라이브러리만으로 계산한다(numpy 도입 회피) — 차원이 작은
범위에서는 충분히 빠르고, 인메모리 구현의 의도(테스트 단순화) 에 맞다.
"""

from __future__ import annotations

import math

from shared.domain.ports import VectorMatch, VectorRecord
from shared.domain.values import NodeId, Sensitivity, Vector


def _cosine_similarity(a: Vector, b: Vector) -> float:
    """두 벡터의 코사인 유사도를 -1~1 범위로 돌려준다.

    한 벡터가 영벡터이면 분모가 0 이 되므로 0.0 으로 정의한다 — 영벡터는
    의미 표상이 없다고 본다.
    """
    if a.dim != b.dim:
        raise ValueError(
            f"두 벡터의 차원이 다릅니다: {a.dim} vs {b.dim}. 검색 입력의 차원이 "
            f"저장된 벡터와 일치해야 합니다."
        )
    dot = sum(x * y for x, y in zip(a.values, b.values))
    norm_a = math.sqrt(sum(x * x for x in a.values))
    norm_b = math.sqrt(sum(y * y for y in b.values))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class InMemoryVectorStore:
    """sensitivity 별 컬렉션을 분리해 코사인 유사도 검색을 제공하는 인메모리 저장소.

    public / private 두 컬렉션은 dict 로 분리 관리하며 cross-collection 검색은
    명시적 메서드(search_in_scope) 로만 노출한다. 기본 search() 는 public 만
    본다 — 호출자가 의식적으로 private 을 검색하려고 할 때만 그 게이트를 통과
    시킨다.
    """

    def __init__(self) -> None:
        """빈 두 컬렉션으로 시작한다."""
        self._collections: dict[Sensitivity, dict[NodeId, VectorRecord]] = {
            "public": {},
            "private": {},
        }

    def count(self, sensitivity: Sensitivity) -> int:
        """주어진 컬렉션의 레코드 수를 돌려준다 (테스트/관찰용)."""
        return len(self._collections[sensitivity])

    async def add(self, *, record: VectorRecord) -> None:
        """레코드 한 건을 sensitivity 컬렉션에 저장(또는 갱신)한다.

        같은 node_id 가 이미 있으면 새로 만들지 않고 그대로 덮어쓴다 — 업서트
        의미를 가진다.
        """
        self._collections[record.sensitivity][record.node_id] = record

    async def search(self, *, vector: Vector, top_k: int) -> list[VectorMatch]:
        """기본 검색 — public 컬렉션 안에서만 비교한다.

        sensitivity_scope 인자를 명시적으로 받지 않는 이유: 도메인 호출자의
        실수로 private 이 새는 것을 막기 위해 기본 동작은 가장 안전한 쪽으로
        고정한다. private 검색이 필요한 경우 search_in_scope 를 명시 호출해야
        한다.
        """
        return await self.search_in_scope(
            vector=vector, top_k=top_k, sensitivity="public"
        )

    async def search_in_scope(
        self, *, vector: Vector, top_k: int, sensitivity: Sensitivity
    ) -> list[VectorMatch]:
        """지정된 sensitivity 컬렉션 안에서 코사인 유사도 top_k 를 돌려준다.

        결과는 점수 내림차순(가장 유사한 것부터) 으로 정렬된다. 빈 컬렉션이면
        빈 리스트를 돌려준다.
        """
        records = self._collections[sensitivity].values()
        scored: list[tuple[float, VectorRecord]] = []
        for rec in records:
            score = _cosine_similarity(vector, rec.vector)
            scored.append((score, rec))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            VectorMatch(
                node_id=rec.node_id,
                score=score,
                snippet=str(rec.metadata.get("snippet", "")),
            )
            for score, rec in scored[:top_k]
        ]
