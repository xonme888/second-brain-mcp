"""second_brain — 휘발되는 학습을 자동으로 누적·연결·회상하는 도메인.

apps/shared 의 토대(Settings, 로깅, Port Protocol, MCP/A2A boilerplate, LLM/
Embedding 라우팅) 위에 도메인 특수 엔티티와 어댑터를 얹는다. Hexagonal
의존성 방향을 엄격히 따른다 — domain 은 어떤 인프라/프레임워크도 import
하지 않는다.
"""
