"""second_brain.infrastructure — 도메인 Port 의 어댑터 구현.

이 패키지의 어댑터들은 도메인 엔티티와 도메인 Port 만 의존한다. 실제 외부
SDK (Neo4j driver, Anthropic SDK 등) 를 사용하는 어댑터는 각자 모듈에서
명시적으로 import 한다 — domain 패키지로 새지 않게.
"""
