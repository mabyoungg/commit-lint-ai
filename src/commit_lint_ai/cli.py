"""click 기반 CLI 진입점.

명령 정의만 두고 실제 동작은 각 모듈에 맡긴다.
"""

import contextlib
import sys

import click

from .config import load_config
from .diagnostics import run_diagnostics
from .hook import run_check
from .installer import (
    HookInstallError,
    HookUninstallError,
    install_hook,
    uninstall_hook,
)
from .llm_client import warm_up_model


def _force_utf8_output() -> None:
    """stdout/stderr을 UTF-8로 강제한다.

    Windows에서는 콘솔에 연결되지 않은 stdout(예: Git Bash/MinTTY)의 경우 Python이
    시스템 로케일의 코드페이지(예: cp949)를 기본 인코딩으로 사용해, 한글 출력이
    깨지는 경우가 있다. 명시적으로 UTF-8로 재설정해 이 문제를 방지한다.
    """
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8")


@click.group()
@click.version_option()
def main() -> None:
    """commit-lint-ai: local LLM 기반 커밋 메시지 제안 도구"""
    _force_utf8_output()


@main.command()
@click.option(
    "--warm-up/--no-warm-up",
    default=True,
    help="설치 후 LLM 모델을 미리 예열해 첫 커밋의 콜드스타트 지연을 줄인다.",
)
def init(warm_up: bool) -> None:
    """저장소에 commit-msg 훅을 설치한다."""
    try:
        result = install_hook()
    except HookInstallError as exc:
        raise click.ClickException(str(exc)) from exc

    if result.backup_path is not None:
        click.echo(
            f"commit-lint-ai: 이미 있던 commit-msg 훅을 {result.backup_path}로 백업했습니다."
        )
        click.echo(
            "  그 훅은 더 이상 실행되지 않습니다. 되돌리려면 백업 파일을 원래 이름으로 옮기세요."
        )
    click.echo(f"commit-lint-ai: 훅을 설치했습니다 ({result.hook_path})")

    if not warm_up:
        return

    config = load_config()
    if not config.enabled:
        return

    click.echo(f"commit-lint-ai: {config.model} 모델을 예열하는 중...")
    if warm_up_model(model=config.model):
        click.echo("commit-lint-ai: 모델 예열 완료.")
    else:
        click.echo(
            "commit-lint-ai: 모델 예열에 실패했습니다 "
            "(Ollama가 설치/실행 중이 아닐 수 있음). 첫 커밋에서 응답이 느릴 수 있습니다."
        )


@main.command()
@click.option("--force", is_flag=True, help="commit-lint-ai가 설치한 훅이 아니어도 제거한다.")
def uninstall(force: bool) -> None:
    """저장소에서 commit-msg 훅을 제거한다."""
    try:
        removed = uninstall_hook(force=force)
    except HookUninstallError as exc:
        raise click.ClickException(str(exc)) from exc

    if removed is None:
        click.echo("commit-lint-ai: 제거할 훅이 없습니다.")
    else:
        click.echo(f"commit-lint-ai: 훅을 제거했습니다 ({removed})")


@main.command()
@click.argument("commit_msg_file")
def check(commit_msg_file: str) -> None:
    """commit-msg 훅에서 호출되어 커밋 메시지를 검사한다."""
    run_check(commit_msg_file, echo=click.echo)


@main.command()
def doctor() -> None:
    """설치 상태와 실행 환경을 진단한다."""
    if not run_diagnostics():
        raise SystemExit(1)
