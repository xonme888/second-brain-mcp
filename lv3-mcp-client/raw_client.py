"""raw_client.py — MCP 프로토콜을 SDK 없이 손으로 짜보기.

목적
====
SDK 가 감춰주는 JSON-RPC 메시지를 직접 만들어 보내고
서버가 보내는 응답을 그대로 출력해서 "MCP 가 어떻게 생겼는지" 눈으로 본다.

전송 방식
========
- stdio: Lv2 서버를 subprocess 로 띄워 stdin/stdout 으로 통신한다.
- 인코딩: NDJSON (Newline-Delimited JSON) — 한 줄에 JSON 메시지 하나.
  LSP 식 Content-Length 헤더는 쓰지 않는다.

이 파일이 보여주는 한 사이클
==========================
1. 서버 프로세스 띄우기 (subprocess)
2. initialize 요청 — 클라이언트/서버 자기소개와 protocolVersion 합의
3. notifications/initialized — "준비됐어" 알림 (응답 없음)
4. tools/list — 어떤 도구가 있는지 묻기
5. tools/call (add_memo) — 도구 실제 호출
6. tools/call (list_memos) — 결과 확인
7. 종료
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

# Lv2 서버 디렉토리 경로 — 같은 부모(case-study/test/) 아래 lv2-mcp-server
SERVER_DIR = Path(__file__).resolve().parent.parent / "lv2-mcp-server"


# ---------------------------------------------------------------------------
# 0. 서버 프로세스 띄우기
# ---------------------------------------------------------------------------
# uv 가 Lv2 의 venv 를 활성화해서 server.py 를 실행하도록 위임한다.
# stdin/stdout 은 파이프로 잡고, stderr 는 우리 터미널에 그대로 흐르게 둔다
# (서버 측 에러 로그를 바로 보기 위해).
#
# bufsize=1 + text=True 조합: 한 줄 단위 텍스트 입출력.
# ---------------------------------------------------------------------------
proc = subprocess.Popen(
    ["uv", "--directory", str(SERVER_DIR), "run", "python", "server.py"],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=sys.stderr,
    text=True,
    bufsize=1,
)


def send(method: str, params: dict[str, Any] | None = None, request_id: int | None = None) -> None:
    """JSON-RPC 메시지 한 줄을 서버 stdin 으로 보낸다.

    request_id 가 있으면 'request' (응답을 받음).
    request_id 가 없으면 'notification' (응답 없음).
    """
    msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        msg["params"] = params
    if request_id is not None:
        msg["id"] = request_id

    line = json.dumps(msg, ensure_ascii=False)
    print(f"\n>>> CLIENT → SERVER\n{json.dumps(msg, ensure_ascii=False, indent=2)}")
    assert proc.stdin is not None
    proc.stdin.write(line + "\n")
    proc.stdin.flush()


def recv() -> dict[str, Any]:
    """서버 stdout 에서 JSON-RPC 메시지 한 줄을 받아 dict 로 돌려준다."""
    assert proc.stdout is not None
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError("서버가 응답 없이 종료되었습니다.")
    msg = json.loads(line)
    print(f"\n<<< SERVER → CLIENT\n{json.dumps(msg, ensure_ascii=False, indent=2)}")
    return msg


def section(title: str) -> None:
    """단계 구분용 헤더."""
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


try:
    # -----------------------------------------------------------------------
    # 1. initialize — 핸드셰이크
    # -----------------------------------------------------------------------
    # 클라이언트가 서버에게: "내가 쓰는 protocolVersion 은 X, capabilities 는 비어있어,
    # 내 이름은 raw-client 야". 서버는 자기 이름과 capabilities 로 답한다.
    section("STEP 1. initialize — 자기소개와 버전 합의")
    send(
        "initialize",
        {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "raw-client", "version": "0.1.0"},
        },
        request_id=1,
    )
    recv()

    # -----------------------------------------------------------------------
    # 2. notifications/initialized — "준비 완료" 알림
    # -----------------------------------------------------------------------
    # 응답을 기대하지 않는 단방향 메시지(notification)이므로 id 가 없다.
    # 서버는 이 알림을 받고 비로소 정상 동작 모드로 들어간다.
    section("STEP 2. notifications/initialized — 알림 (응답 없음)")
    send("notifications/initialized")

    # -----------------------------------------------------------------------
    # 3. tools/list — 도구 카탈로그 받기
    # -----------------------------------------------------------------------
    # 서버가 어떤 도구를 제공하는지 묻는다. 응답에는 각 도구의 name, description,
    # inputSchema(JSON Schema) 가 들어 있다. 이 inputSchema 는 우리가 server.py 에
    # 적었던 타입 힌트와 docstring 으로부터 자동 생성된 것이다.
    section("STEP 3. tools/list — 어떤 도구가 있는지 묻기")
    send("tools/list", request_id=2)
    recv()

    # -----------------------------------------------------------------------
    # 4. tools/call (add_memo) — 도구 실제 호출
    # -----------------------------------------------------------------------
    # name 은 도구 이름, arguments 는 inputSchema 를 따르는 인자 객체.
    # 응답의 content 는 LLM 친화적 표현(보통 텍스트 블록 배열)이다.
    section("STEP 4. tools/call (add_memo) — 메모 추가")
    send(
        "tools/call",
        {
            "name": "add_memo",
            "arguments": {"content": "Lv3 raw client 에서 호출한 메모"},
        },
        request_id=3,
    )
    recv()

    # -----------------------------------------------------------------------
    # 5. tools/call (list_memos) — 방금 추가한 메모가 보이는지 확인
    # -----------------------------------------------------------------------
    section("STEP 5. tools/call (list_memos) — 목록 조회")
    send("tools/call", {"name": "list_memos", "arguments": {}}, request_id=4)
    recv()

finally:
    # -----------------------------------------------------------------------
    # 6. 종료
    # -----------------------------------------------------------------------
    # stdin 을 닫으면 서버는 EOF 를 받고 자연스럽게 종료된다.
    section("STEP 6. 연결 종료")
    if proc.stdin:
        proc.stdin.close()
    try:
        proc.wait(timeout=5)
        print(f"서버 프로세스 종료 (exit code: {proc.returncode})")
    except subprocess.TimeoutExpired:
        proc.terminate()
        print("타임아웃 — 강제 종료")
