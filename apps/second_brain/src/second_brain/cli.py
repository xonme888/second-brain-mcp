"""sb — Second Brain 로컬 CLI.

Claude Code 우회 경로. 민감 콘텐츠(일기, QT) 는 Anthropic 클라우드를 거치는
Claude Code 입력창에 들어가면 안 되므로, private 캡처는 반드시 이 CLI 로 처리.

설치 후 사용 (apps/second_brain 패키지에서):
    uv run sb capture-private --text "오늘의 묵상"
    uv run sb capture-public  --text "공개 메모"
    uv run sb recall today
    uv run sb recall answer --card-id c-xxx --answer "..."
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, cast

import click


def _mode_from_env() -> Literal["fake", "real"]:
    """SECONDBRAIN_MODE 가 'fake' 면 fake, 그 외엔 real."""
    raw = os.environ.get("SECONDBRAIN_MODE", "real").lower()
    return cast("Literal['fake', 'real']", "fake" if raw == "fake" else "real")

from second_brain.composition import compose_services
from second_brain.domain.capture_service import CaptureRequest
from second_brain.domain.entities import SourceKind
from second_brain.observability_setup import configure_logging_for_main
from shared.domain.values import CardId, Sensitivity


def _read_text(text_arg: str | None, file_arg: Path | None) -> str:
    """--text 또는 --file 중 하나로 본문을 받아 돌려준다."""
    if text_arg and file_arg:
        raise click.BadParameter("--text 와 --file 은 동시에 사용할 수 없습니다.")
    if file_arg:
        return file_arg.read_text(encoding="utf-8")
    if text_arg:
        return text_arg
    # 둘 다 없으면 stdin 에서 읽는다
    return sys.stdin.read()


@click.group()
def cli() -> None:
    """sb — Second Brain 로컬 CLI."""


@cli.command(name="capture-private")
@click.option("--text", "text_arg", help="캡처할 본문")
@click.option(
    "--file",
    "file_arg",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="캡처할 본문 파일",
)
def capture_private(text_arg: str | None, file_arg: Path | None) -> None:
    """민감 콘텐츠 캡처 — sensitivity=private 강제, 외부 LLM/임베딩 호출 0건.

    일기, QT, 개인 메모 등 외부 클라우드로 새면 안 되는 콘텐츠 전용.
    """
    text = _read_text(text_arg, file_arg)
    asyncio.run(_capture_async(text=text, sensitivity="private"))


@cli.command(name="capture-public")
@click.option("--text", "text_arg", help="캡처할 본문")
@click.option(
    "--file",
    "file_arg",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="캡처할 본문 파일",
)
def capture_public(text_arg: str | None, file_arg: Path | None) -> None:
    """공개 콘텐츠 캡처 — Claude Code 와 동일한 경로 (테스트/스크립트 용)."""
    text = _read_text(text_arg, file_arg)
    asyncio.run(_capture_async(text=text, sensitivity="public"))


async def _capture_async(*, text: str, sensitivity: Sensitivity) -> None:
    """capture 한 호출을 실제 어댑터로 실행하고 결과를 stdout 에 찍는다."""
    configure_logging_for_main()
    async with compose_services(mode=_mode_from_env()) as composed:
        result = await composed.capture.capture(
            request=CaptureRequest(
                source_kind=SourceKind.MARKDOWN,
                raw_payload={"text": text},
                declared_sensitivity=sensitivity,
            ),
            now=datetime.now(timezone.utc),
        )
    click.echo("✔ 캡처 완료")
    click.echo(f"  node_id      : {result.node_id}")
    click.echo(f"  card_id      : {result.card_id}")
    click.echo(f"  schedule_id  : {result.schedule_id}")
    click.echo(f"  연결된 노드  : {result.similar_nodes_found}")
    click.echo(f"  생성된 엣지  : {result.edges_created}")
    click.echo(f"  vault export : {'예' if result.exported else '아니오 (private 또는 vault 미설정)'}")


@cli.group(name="recall")
def recall_group() -> None:
    """회상 모드 — today / answer."""


@recall_group.command(name="today")
@click.option("--limit", default=20, type=int, help="최대 카드 수")
def recall_today(limit: int) -> None:
    """오늘 due 인 카드 목록을 보여준다."""

    async def _run() -> None:
        configure_logging_for_main()
        async with compose_services(mode=_mode_from_env()) as composed:
            items = await composed.recall.today(
                now=datetime.now(timezone.utc), limit=limit
            )
        if not items:
            click.echo("오늘 회상할 카드가 없습니다.")
            return
        click.echo(f"오늘 회상할 카드 {len(items)}장:")
        for it in items:
            click.echo(f"  [{it.card.id}] {it.card.title}")
            click.echo(f"    → {it.card.summary[:80]}{'...' if len(it.card.summary) > 80 else ''}")

    asyncio.run(_run())


@recall_group.command(name="answer")
@click.option("--card-id", required=True, help="답변할 카드 id")
@click.option("--answer", required=True, help="사용자 답변")
def recall_answer(card_id: str, answer: str) -> None:
    """카드 한 장에 대한 답변을 평가하고 다음 일정을 갱신한다."""

    async def _run() -> None:
        configure_logging_for_main()
        async with compose_services(mode=_mode_from_env()) as composed:
            outcome = await composed.recall.submit_answer(
                card_id=CardId(card_id),
                answer=answer,
                now=datetime.now(timezone.utc),
            )
        click.echo("✔ 평가 완료")
        click.echo(f"  verdict       : {outcome.verdict}")
        click.echo(f"  rationale     : {outcome.rationale}")
        click.echo(f"  다음 due_at   : {outcome.new_schedule.due_at.isoformat()}")
        click.echo(f"  interval(일)  : {outcome.new_schedule.interval_days}")
        click.echo(f"  ease_factor   : {outcome.new_schedule.ease_factor:.2f}")

    asyncio.run(_run())


def main() -> None:
    """setuptools/uv entry point — `sb` 명령으로 호출된다."""
    cli()


if __name__ == "__main__":
    main()
