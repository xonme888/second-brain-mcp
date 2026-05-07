"""second_brain.presentation — A2A 서버, MCP 도구 진입점, MCP Facade.

도메인 서비스를 외부 호출자(에이전트, MCP 클라이언트, CLI) 에 노출하는 얇은
계층. 비즈니스 로직은 domain 패키지에서 가져오고, 여기서는 직렬화/변환/요청
디스패치만 한다.
"""
