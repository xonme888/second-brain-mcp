"""LLM 호출용 프롬프트 빌더 — 분류와 요약.

도메인이 LLM 에게 무엇을 묻는지를 정의한다. LLM 클라이언트 자체는 인프라
(`LLMRouter`) 가 담당하고, 여기서는 "어떤 프롬프트로 무엇을 받아야 하는가"
의 도메인 지식만 담는다.

프롬프트 설계 원칙:
- 한국어로 명확한 지시
- 구조화 응답이 필요하면 JSON 한 객체만 응답하도록 강제
- 응답 형식 예시를 함께 보여주는 few-shot 패턴 (응답 일관성↑)
"""

from __future__ import annotations


def build_classification_prompt(text: str) -> str:
    """분류 프롬프트 — topic 한 단어와 tags 목록을 JSON 으로 받는다.

    응답 예:
        {"topic": "심리학", "tags": ["확증편향", "메타인지", "인지편향"]}

    LLM 이 가끔 마크다운 코드블록으로 감싸거나 설명 텍스트를 덧붙이므로,
    호출 측에서 응답 안의 첫 `{...}` 블록을 찾아 파싱한다.
    """
    return f"""다음 텍스트를 분류하세요. 응답은 JSON 한 객체만 출력하고, 설명을 덧붙이지 마세요.

텍스트:
{text}

응답 형식:
{{"topic": "주제 한 단어 (예: 심리학, 금융, 영성, 기술, 비즈니스, 일반)", "tags": ["핵심 키워드", "최대 5개"]}}

응답:"""


def build_summarization_prompt(text: str) -> str:
    """요약 프롬프트 — 1~2 문장 한국어 요약.

    원문이 짧으면(첫 200자 이하) 요약 의미가 없으므로 호출 측이 LLM 호출
    자체를 건너뛸 수도 있다 — 비용 절감.
    """
    return f"""다음 텍스트를 한국어로 1~2 문장으로 요약하세요. 핵심 개념과 주요 주장을 포함하되 군더더기는 빼세요. 요약문만 출력하고 다른 말은 덧붙이지 마세요.

텍스트:
{text}

요약:"""


def build_edge_classification_prompt(
    *,
    new_title: str,
    new_summary: str,
    candidates: list[dict],
) -> str:
    """엣지 타입 분류 프롬프트 — 새 노드와 유사 기존 노드들 사이의 관계를 일괄 분류.

    candidates: [{"id": ..., "snippet": ...}, ...] 형태. snippet 은 vector
    match 의 짧은 발췌이며 본문 전체는 아니다 — 비용/속도 trade-off.

    한 번의 호출로 모든 후보를 분류해 호출 횟수를 N → 1 로 줄인다 (캡처
    1건당 LLM 호출 총합: 분류 1 + 요약 0~1 + 엣지 0~1 = 1~3 회).

    응답 예:
        {"edges": [
            {"to_id": "n-abc", "edge_type": "IS_A"},
            {"to_id": "n-def", "edge_type": "EXTENDS"}
        ]}
    """
    candidate_lines = "\n".join(
        f'{i + 1}. id="{c["id"]}" | 발췌: {c["snippet"]}'
        for i, c in enumerate(candidates)
    )
    return f"""새로 들어온 지식 노드와 기존의 유사 노드들 사이의 의미적 관계를 분류하세요.

새 노드:
제목: {new_title}
요약: {new_summary}

기존 유사 노드 후보:
{candidate_lines}

각 기존 노드와 새 노드의 관계를 다음 5가지 중 하나로 분류:
- IS_A: 새 노드가 기존 노드의 하위/구체 개념 (예: "확증편향" IS_A "인지편향")
- EXTENDS: 새 노드가 기존 노드의 논점을 확장·심화
- CONTRADICTS: 새 노드가 기존 노드의 주장과 충돌·반박
- TAUGHT_BY: 새 노드가 기존 노드(인물/저자/책) 의 가르침을 가져옴
- RELATED: 위 중 어느 것도 명확치 않은 일반적 관련성

응답은 JSON 한 객체만, 설명 없이:
{{"edges": [{{"to_id": "기존 노드 id", "edge_type": "IS_A|EXTENDS|CONTRADICTS|TAUGHT_BY|RELATED"}}]}}

응답:"""
