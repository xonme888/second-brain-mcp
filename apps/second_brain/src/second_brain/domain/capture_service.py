"""CaptureOrchestratorService — 캡처 한 사이클의 도메인 서비스.

7단계 흐름을 도메인 레이어에서 직렬로 표현한다. 각 단계는 외부 어댑터(Port
구현) 에 위임하므로 이 서비스 자체는 어떤 인프라도 직접 사용하지 않는다.

흐름:
1. SourceAdapter.extract → 정규화된 텍스트 + Source 메타
2. classifier (LLMRouter 호출 — 실제 LLM 분류, JSON 파싱 실패 시 휴리스틱 fallback)
3. embedding (EmbeddingRouter 통해) → vector
4. vector store search → 유사 노드 top-k
5. summarizer (LLMRouter 호출 — 실제 LLM 요약. 짧은 텍스트는 LLM 호출 생략)
6. KnowledgeGraph upsert → Node + Edges
7. SRS schedule → ReviewSchedule
8. ObsidianExporter — public 만 vault export

LLM 호출의 sensitivity 라우팅은 LLMRouter 가 책임진다 — 도메인은 declared_sensitivity
를 그대로 LLMRequest 에 박아 보내고, public 이면 외부, private 이면 로컬로 자동 분기.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from second_brain.domain.prompts import (
    build_classification_prompt,
    build_edge_classification_prompt,
    build_summarization_prompt,
)

from second_brain.domain.entities import (
    Card,
    CaptureSession,
    CaptureSessionStatus,
    KnowledgeEdge,
    KnowledgeNode,
    SourceKind,
)
from second_brain.domain.ports import (
    CardRepositoryPort,
    KnowledgeGraphPort,
    SourceAdapterPort,
    SrsSchedulerPort,
)
from shared.domain.ports import (
    EmbeddingPort,
    EmbeddingRequest,
    LLMRequest,
    LLMRouterPort,
    VectorRecord,
    VectorStorePort,
)
from shared.domain.values import CardId, EdgeId, EdgeType, NodeId, Sensitivity
from shared.infra_obsidian import ObsidianExporterPort


@dataclass(frozen=True, slots=True)
class CaptureRequest:
    """캡처 한 호출의 입력."""

    source_kind: SourceKind
    raw_payload: dict[str, Any]
    declared_sensitivity: Sensitivity = "public"


@dataclass(frozen=True, slots=True)
class CaptureResult:
    """캡처 한 호출의 결과."""

    node_id: NodeId
    card_id: CardId
    schedule_id: str
    edges_created: int
    similar_nodes_found: int
    session: CaptureSession
    exported: bool = False
    """Obsidian vault 로 export 됐는지 여부. private 카드는 항상 False."""


class CaptureOrchestratorService:
    """캡처 7단계를 어댑터들에 위임해 직렬 실행하는 도메인 서비스.

    어댑터들은 생성자로 주입받는다. 어떤 어댑터가 들어오는지(인메모리/Neo4j
    /Anthropic 등) 는 이 서비스가 모른다 — Port 만 만족하면 된다.
    """

    def __init__(
        self,
        *,
        source_adapters: dict[SourceKind, SourceAdapterPort],
        embedding: EmbeddingPort,
        vector_store: VectorStorePort,
        llm: LLMRouterPort,
        graph: KnowledgeGraphPort,
        cards: CardRepositoryPort,
        srs: SrsSchedulerPort,
        obsidian: ObsidianExporterPort,
        similarity_threshold: float = 0.55,
    ) -> None:
        """모든 어댑터를 명시적으로 받는다 — DI 컨테이너 없이 호출 측에서 조립.

        similarity_threshold: 유사도 점수가 이 값 미만이면 엣지를 만들지 않고
        "새로운 영역" 으로 처리한다 (PRD-003 시나리오 D).

        obsidian: ObsidianExporterPort. vault 미설정 환경에서는 NoopObsidianAdapter
        가 주입되며, public 카드는 vault 에 마크다운으로 export 되고 private 은
        진입 즉시 무시된다.
        """
        self._source_adapters = source_adapters
        self._embedding = embedding
        self._vectors = vector_store
        self._llm = llm
        self._graph = graph
        self._cards = cards
        self._srs = srs
        self._obsidian = obsidian
        self._sim_threshold = similarity_threshold

    async def capture(
        self, *, request: CaptureRequest, now: datetime
    ) -> CaptureResult:
        """7단계 캡처 흐름을 실행하고 CaptureResult 를 돌려준다.

        sensitivity 는 declared 값으로 시작하고, 분류기가 갱신할 수 있다.
        실패 시 CaptureSession 은 FAILED 상태로 표시된다.
        """
        session_id = f"sess-{uuid.uuid4().hex[:8]}"
        source_id = f"src-{uuid.uuid4().hex[:8]}"
        session = CaptureSession.start(
            id=session_id,
            source_id=source_id,
            sensitivity=request.declared_sensitivity,
            now=now,
        )

        # 1. extract
        adapter = self._source_adapters.get(request.source_kind)
        if adapter is None:
            raise ValueError(
                f"등록되지 않은 source_kind: {request.source_kind}. "
                f"가능한 값: {list(self._source_adapters.keys())}"
            )
        text, source = await adapter.extract(
            raw_payload=request.raw_payload,
            source_id=source_id,
            captured_at=now,
        )

        # 2. classify (단순 더미 — 후속 단계에서 진짜 LLM 분류로 교체)
        session = session.advance_to(CaptureSessionStatus.CLASSIFYING)
        classification = await self._분류(
            text=text, declared_sensitivity=request.declared_sensitivity
        )
        sensitivity: Sensitivity = classification["sensitivity"]

        # 3. embed
        session = session.advance_to(CaptureSessionStatus.EMBEDDING)
        embed_resp = await self._embedding.embed(
            request=EmbeddingRequest(text=text, sensitivity=sensitivity)
        )

        # 4. search
        session = session.advance_to(CaptureSessionStatus.SEARCHING)
        # public/private 별로 적절한 컬렉션을 찾도록 호출 — InMemoryVectorStore
        # 의 경우 search() 가 기본 public, private 은 search_in_scope 로
        if sensitivity == "private" and hasattr(self._vectors, "search_in_scope"):
            similar = await self._vectors.search_in_scope(  # type: ignore[attr-defined]
                vector=embed_resp.vector, top_k=3, sensitivity="private"
            )
        else:
            similar = await self._vectors.search(
                vector=embed_resp.vector, top_k=3
            )

        # 임계 미만은 무시 — "새로운 영역" 처리
        relevant = [m for m in similar if m.score >= self._sim_threshold]

        # 5. curate (단순 요약 — 후속에서 curator-agent 로 교체)
        session = session.advance_to(CaptureSessionStatus.CURATING)
        node_id = NodeId(f"n-{uuid.uuid4().hex[:8]}")
        card_id = CardId(f"c-{uuid.uuid4().hex[:8]}")
        title = self._제목_추출(text)
        summary = await self._요약(text=text, sensitivity=sensitivity)

        node = KnowledgeNode(
            id=node_id,
            title=title,
            summary=summary,
            topic=classification["topic"],
            tags=tuple(classification["tags"]),
            sensitivity=sensitivity,
            source_id=source.id,
            created_at=now,
            embedding_ref=f"vec-{node_id}",
        )

        card = Card(
            id=card_id,
            node_id=node_id,
            title=title,
            summary=summary,
            tags=tuple(classification["tags"]),
            sensitivity=sensitivity,
            source_uri=source.uri,
            linked_card_ids=tuple(),  # 후속 단계에서 curator 가 채움
            created_by="capture-service",
            created_at=now,
        )

        # 5.5. 엣지 타입 분류 — 후보가 있으면 LLM 한 번 호출로 일괄 분류
        edge_types_by_node: dict[NodeId, EdgeType] = {}
        if relevant:
            edge_types_by_node = await self._엣지_타입_분류(
                new_title=title,
                new_summary=summary,
                candidates=relevant,
                sensitivity=sensitivity,
            )

        # 6. persist (graph + vector + card)
        session = session.advance_to(CaptureSessionStatus.PERSISTING)
        await self._graph.upsert_node(node=node)
        await self._vectors.add(
            record=VectorRecord(
                node_id=node_id,
                vector=embed_resp.vector,
                sensitivity=sensitivity,
                metadata={"snippet": summary[:80]},
            )
        )
        await self._cards.save(card=card)

        edges_created = 0
        for match in relevant:
            # 분류 결과에서 가져오되 누락이면 RELATED fallback
            edge_type = edge_types_by_node.get(match.node_id, EdgeType.RELATED)
            edge = KnowledgeEdge(
                id=EdgeId(f"e-{uuid.uuid4().hex[:8]}"),
                from_node_id=node_id,
                to_node_id=match.node_id,
                edge_type=edge_type,
                weight=match.score,
                created_at=now,
            )
            await self._graph.upsert_edge(edge=edge)
            edges_created += 1

        # 7. schedule (SRS 등록)
        sched = await self._srs.schedule(card_id=card_id, now=now)

        # 8. obsidian export — public 카드만 (어댑터가 sensitivity 첫 줄 가드)
        export_result = await self._obsidian.export_card(card=card)

        session = session.advance_to(
            CaptureSessionStatus.COMPLETED, finished_at=now
        )

        return CaptureResult(
            node_id=node_id,
            card_id=card_id,
            schedule_id=sched.id,
            edges_created=edges_created,
            similar_nodes_found=len(relevant),
            session=session,
            exported=not export_result.skipped,
        )

    # -----------------------------------------------------------------------
    # LLM 분류 / 요약 — sensitivity 라우팅된 LLMRouter 호출
    # -----------------------------------------------------------------------

    # 짧은 텍스트는 요약 LLM 호출이 의미 없어 그대로 사용 — 비용 절감용 임계값.
    _SUMMARIZE_LLM_LENGTH_THRESHOLD = 200

    async def _분류(
        self, *, text: str, declared_sensitivity: Sensitivity
    ) -> dict[str, Any]:
        """LLMRouter 로 분류 호출 — JSON 응답을 파싱해 topic, tags 추출.

        sensitivity 는 사용자 declared 값을 그대로 유지한다 (LLM 이 임의로
        public/private 을 바꾸지 못함 — 사용자 의도 우선).

        LLM 응답이 JSON 으로 파싱되지 않으면 휴리스틱 분류로 fallback 한다.
        Fake LLM(테스트) / 실제 LLM 의 가끔 어색한 응답 모두에 안전하다.
        """
        sensitivity = declared_sensitivity

        prompt = build_classification_prompt(text)
        try:
            response = await self._llm.complete(
                request=LLMRequest(
                    prompt=prompt,
                    sensitivity=sensitivity,
                    max_tokens=200,
                )
            )
            parsed = self._응답에서_JSON_추출(response.text)
        except Exception:
            parsed = None

        if parsed is None or "topic" not in parsed or "tags" not in parsed:
            # LLM 호출 실패 또는 비표준 응답 — 휴리스틱 fallback
            parsed = self._휴리스틱_분류(text)

        return {
            "topic": str(parsed.get("topic", "일반")),
            "tags": list(parsed.get("tags", ["일반"])) or ["일반"],
            "sensitivity": sensitivity,
        }

    async def _요약(self, *, text: str, sensitivity: Sensitivity) -> str:
        """LLMRouter 로 요약 호출. 짧은 텍스트(임계 미만) 는 LLM 호출 생략.

        LLM 호출이 실패하거나 빈 응답이면 원문 앞부분을 그대로 사용 (안전 fallback).
        """
        text_stripped = text.strip()
        if len(text_stripped) < self._SUMMARIZE_LLM_LENGTH_THRESHOLD:
            return text_stripped

        prompt = build_summarization_prompt(text_stripped)
        try:
            response = await self._llm.complete(
                request=LLMRequest(
                    prompt=prompt,
                    sensitivity=sensitivity,
                    max_tokens=300,
                )
            )
            summary = response.text.strip()
            if summary:
                return summary
        except Exception:
            pass

        # fallback — 원문 앞부분
        return text_stripped[: self._SUMMARIZE_LLM_LENGTH_THRESHOLD]

    async def _엣지_타입_분류(
        self,
        *,
        new_title: str,
        new_summary: str,
        candidates: list[Any],  # list[VectorMatch], 순환 import 회피해 Any
        sensitivity: Sensitivity,
    ) -> dict[NodeId, EdgeType]:
        """LLM 한 번 호출로 모든 엣지 후보의 의미적 관계를 분류한다.

        반환: {to_node_id: EdgeType} 매핑. LLM 응답이 누락한 노드는 호출 측이
        RELATED 로 fallback 하므로 여기선 따로 채우지 않는다.

        실패 시(LLM 에러 / JSON 파싱 실패 / 알 수 없는 edge_type) 빈 dict
        반환 → 호출 측에서 모든 엣지가 RELATED 로 떨어진다 (안전 fallback).

        sensitivity 는 분류 LLM 호출에도 그대로 전달 — private 콘텐츠는 로컬
        Ollama 로 라우팅 (LLMRouter 가 게이트).
        """
        candidates_meta = [
            {"id": str(m.node_id), "snippet": m.snippet or "(발췌 없음)"}
            for m in candidates
        ]
        prompt = build_edge_classification_prompt(
            new_title=new_title,
            new_summary=new_summary,
            candidates=candidates_meta,
        )

        try:
            response = await self._llm.complete(
                request=LLMRequest(
                    prompt=prompt,
                    sensitivity=sensitivity,
                    max_tokens=400,
                )
            )
            parsed = self._응답에서_JSON_추출(response.text)
        except Exception:
            return {}

        if parsed is None or not isinstance(parsed.get("edges"), list):
            return {}

        # 알려진 EdgeType 만 받아들임 — 모르는 타입은 무시 (호출 측이 RELATED 로)
        known = {e.value for e in EdgeType}
        result: dict[NodeId, EdgeType] = {}
        for edge_dict in parsed["edges"]:
            if not isinstance(edge_dict, dict):
                continue
            to_id = edge_dict.get("to_id")
            edge_type_str = edge_dict.get("edge_type")
            if not to_id or edge_type_str not in known:
                continue
            result[NodeId(str(to_id))] = EdgeType(edge_type_str)

        return result

    @staticmethod
    def _응답에서_JSON_추출(response_text: str) -> dict[str, Any] | None:
        """LLM 응답 텍스트에서 첫 `{...}` 블록을 찾아 JSON 으로 파싱한다.

        실제 LLM 은 가끔 마크다운 코드블록이나 설명 텍스트를 함께 반환한다
        (예: "다음 JSON 입니다:\\n```json\\n{...}\\n```"). 가장 외곽의
        균형 잡힌 중괄호 블록을 단순 정규식으로 찾고 json.loads 시도. 파싱
        실패하면 None.
        """
        match = re.search(r"\{.*\}", response_text, re.DOTALL)
        if match is None:
            return None
        try:
            value = json.loads(match.group(0))
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            return None
        return None

    @staticmethod
    def _휴리스틱_분류(text: str) -> dict[str, Any]:
        """LLM 응답이 못 쓸 때 사용하는 키워드 매칭 fallback.

        본 분기에 자주 들어가면 프롬프트나 모델 설정을 의심해야 한다 — 정상
        흐름이라면 거의 호출되지 않는다.
        """
        topic = "기타"
        tags: list[str] = []
        if any(k in text for k in ["심리학", "인지", "편향", "메타"]):
            topic = "심리학"
            tags.append("심리학")
        if any(k in text for k in ["묵상", "QT", "기도", "말씀"]):
            topic = "영성"
            tags.append("QT")
        if any(k in text for k in ["주식", "투자", "금융", "경제"]):
            topic = "금융"
            tags.append("금융")

        return {
            "topic": topic,
            "tags": tags or ["일반"],
        }

    @staticmethod
    def _제목_추출(text: str) -> str:
        """텍스트에서 제목으로 쓸 첫 줄 또는 처음 40자를 뽑는다."""
        first_line = text.strip().splitlines()[0] if text.strip() else ""
        return first_line[:40] if first_line else "무제"
