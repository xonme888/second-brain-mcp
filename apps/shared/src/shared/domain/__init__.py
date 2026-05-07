"""shared.domain — 도메인 무관 공통 값 타입과 Port Protocol.

이 패키지는 어떤 도메인(Second Brain / 환불 / 새신자 등) 에서도 재사용
가능한 일반 추상화만 둔다. 도메인 특수 엔티티(KnowledgeNode, Order,
Newcomer 등) 와 도메인 특수 Port(KnowledgeGraphPort 등) 는 각 도메인
패키지의 domain/ 하위에 둔다.

Hexagonal 의존성 방향: 이 패키지는 외부(인프라/프레임워크) 의 어떤 모듈도
import 하지 않는다. 표준 라이브러리와 typing 만 사용한다.
"""
