import click

from .hook import HookInstallError, install_hook, run_check


@click.group()
@click.version_option()
def main() -> None:
    """commit-lint-ai: local LLM 기반 커밋 메시지 제안 도구"""


@main.command()
def init() -> None:
    """저장소에 commit-msg 훅을 설치한다."""
    try:
        hook_path = install_hook()
    except HookInstallError as exc:
        raise click.ClickException(str(exc))
    click.echo(f"commit-lint-ai: 훅을 설치했습니다 ({hook_path})")


@main.command()
@click.argument("commit_msg_file")
def check(commit_msg_file: str) -> None:
    """commit-msg 훅에서 호출되어 커밋 메시지를 검사한다."""
    run_check(commit_msg_file, echo=click.echo)
