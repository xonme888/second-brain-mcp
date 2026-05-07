"""도메인 무관 Generic Port Protocol 정의.

여기 정의된 Port 들은 어떤 도메인(Second Brain / 환불 / 새신자 등) 에서도
재사용 가능한 일반 추상화다 — LLM 호출, 임베딩, 벡터 저장. 모두 sensitivity
필드를 1급 시민으로 취급해서 본 프로젝트의 핵심 정책(민감 콘텐츠 외부 호출
금지) 이 타입 단계에서 강제되도록 한다.

도메인 특수 Port (KnowledgeGraphPort, SrsSchedulerPort, SourceAdapterPort,
ObsidianExporterPort 등) 는 각 도메인 패키지의 domain/ 하위로 간다.

Hexagonal 의존성: 이 모듈은 표준 라이브러리와 shared.domain.values 만
import 한다. 인프라/프레임워크/외부 SDK 를 끌어들이지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from shared.domain.values import NodeId, Sensitivity, Vector

# ---------------------------------------------------------------------------
# LLM 라우팅 — sensitivity 보고 외부/로컬 분기
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """LLM 호출 요청을 묶는 불변 입력 값 객체.

    sensitivity 가 라우팅 게이트의 핵심이다. private 으로 표시된 요청은
    외부 API(Anthropic 등) 로 절대 흘러가서는 안 되며, 로컬 LLM(Ollama)
    로만 처리된다. 이 정책은 Adapter 구현체가 진입 즉시 검사한다.

    max_tokens 는 비용 가드의 1차 방어선이라 기본값을 의도적으로 보수적인
    1024 로 둔다 — 본 프로젝트의 분류·요약 작업은 그 안에서 충분히 끝난다.
    """

    prompt: str
    sensitivity: Sensitivity
    max_tokens: int = 1024
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """LLM 호출 결과를 묶는 불변 응답 값 객체.

    llm_used 는 시연/UI/로그에서 "어떤 LLM 으로 처리됐는가" 를 분명히
    하기 위해 항상 채워진다 (예: "anthropic-claude-haiku", "ollama-llama3.2").
    """

    text: str
    llm_used: str


@runtime_checkable
class LLMRouterPort(Protocol):
    """sensitivity 에 따라 외부/로컬 LLM 으로 호출을 분기하는 라우터.

    이 Port 의 구현체는 sensitivity 를 보고 어떤 백엔드를 부를지 결정한다.
    구체 결정 표:
    - public  → 외부 LLM (예: Anthropic Claude)
    - private → 로컬 LLM (예: Ollama)
    구현체가 sensitivity 를 무시하거나 우회하면 본 프로젝트의 핵심 안전
    정책이 깨진다 — 통합 테스트에서 외부 호출 카운트로 단언한다.
    """

    async def complete(self, *, request: LLMRequest) -> LLMResponse:
        """주어진 요청에 대해 LLM 응답 본문과 사용된 모델 표지를 돌려준다."""
        ...


# ---------------------------------------------------------------------------
# 임베딩 — sensitivity 보고 외부/로컬 모델 분기
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EmbeddingRequest:
    """임베딩 호출 요청.

    LLM 라우팅과 같은 sensitivity 게이트를 가진다. private 텍스트는 외부
    임베딩 API(OpenAI 등) 로 보내지 않고 로컬 모델(sentence-transformers
    등) 로만 벡터화한다.
    """

    text: str
    sensitivity: Sensitivity


@dataclass(frozen=True, slots=True)
class EmbeddingResponse:
    """임베딩 호출 결과.

    model_used 가 "fake-local" / "fake-openai" 식으로 채워져 라우팅 결과를
    추적 가능하게 한다.
    """

    vector: Vector
    model_used: str


@runtime_checkable
class EmbeddingPort(Protocol):
    """텍스트를 고정 차원 벡터로 변환하는 임베딩 어댑터.

    구현체는 EmbeddingRequest.sensitivity 를 보고 외부/로컬 모델로 분기한다.
    LLMRouterPort 와 동일한 라우팅 정책을 따른다.
    """

    async def embed(self, *, request: EmbeddingRequest) -> EmbeddingResponse:
        """주어진 요청을 받아 임베딩 벡터와 사용된 모델 표지를 돌려준다."""
        ...


# ---------------------------------------------------------------------------
# 벡터 저장 — 도메인 특수 노드 ID 와 sensitivity 분리 컬렉션
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VectorRecord:
    """벡터 저장소에 저장될 한 행.

    sensitivity 를 명시적으로 들고 있어서 어댑터 구현체가 public/private
    별로 컬렉션을 분리해서 저장하도록 강제한다 — cross-collection 검색은
    명시적 옵션으로만 허용한다 (TRD §11 위험 항목 정렬).
    """

    node_id: NodeId
    vector: Vector
    sensitivity: Sensitivity
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class VectorMatch:
    """벡터 검색 결과의 한 항목.

    score 는 거리 계열 정규화로 0~1 (1 이 가장 유사) 을 가정한다. 구현체가
    다른 척도를 쓰면 정규화는 어댑터에서 끝낸다 — 도메인은 0~1 만 안다.
    """

    node_id: NodeId
    score: float
    snippet: str


@runtime_checkable
class VectorStorePort(Protocol):
    """벡터 저장과 유사도 검색을 담당하는 어댑터.

    구현체는 sensitivity 별 컬렉션 분리를 책임진다. cross-collection 검색이
    필요한 경우 별도 메서드 또는 명시적 인자로만 노출하며, 기본 search 는
    같은 sensitivity 컬렉션 안에서만 비교한다 (호출 측이 sensitivity_scope
    를 추가로 넘기는 패턴은 후속 단계에서 도입).
    """

    async def add(self, *, record: VectorRecord) -> None:
        """레코드 한 건을 적절한 컬렉션에 저장(또는 갱신)한다."""
        ...

    async def search(self, *, vector: Vector, top_k: int) -> list[VectorMatch]:
        """주어진 벡터에 가장 가까운 top_k 개를 점수 내림차순으로 돌려준다."""
        ...
