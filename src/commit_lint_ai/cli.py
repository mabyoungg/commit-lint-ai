import contextlib
import sys
import unicodedata
from pathlib import Path

import click

from .config import CONFIG_FILENAME, Config, load_config
from .git import GitCommandError, resolve_git_dir
from .hook import (
    HookInstallError,
    HookUninstallError,
    hook_path_for,
    install_hook,
    is_our_hook,
    read_hook,
    run_check,
    uninstall_hook,
)
from .llm_client import list_models, warm_up_model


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


_LABEL_WIDTH = 14
_DETAIL_INDENT = " " * 7

_OK = "[ok]"
_FAIL = "[!!]"
_INFO = "[--]"


def _display_width(text: str) -> int:
    """터미널에서 차지하는 칸 수. 한글·한자 등은 두 칸을 차지한다."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _line(mark: str, label: str, detail: str) -> None:
    padding = " " * max(1, _LABEL_WIDTH - _display_width(label))
    click.echo(f"  {mark} {label}{padding}{detail}")


def _check_repository() -> Path | None:
    try:
        git_dir = resolve_git_dir()
    except GitCommandError:
        _line(_FAIL, "저장소", "git 저장소가 아닙니다. 저장소 안에서 실행하세요.")
        return None
    _line(_OK, "저장소", str(git_dir.parent.resolve()))
    return git_dir


def _check_hook() -> bool:
    """훅 파일과, 훅에 박혀 있는 실행 파일 경로가 살아 있는지 확인한다."""
    path = hook_path_for()
    if not path.exists():
        _line(_FAIL, "훅", f"{path} 없음. `commit-lint-ai init`으로 설치하세요.")
        return False

    try:
        content = read_hook(path)
    except OSError as exc:
        # 진단 명령이 트레이스백을 뱉고 죽어서는 안 된다. 못 읽었다는 사실 자체가 진단 결과다.
        _line(_FAIL, "훅", f"{path}를 읽을 수 없습니다: {exc}")
        return False

    if not is_our_hook(content):
        _line(_FAIL, "훅", f"{path}는 다른 도구의 훅으로 보입니다.")
        return False
    _line(_OK, "훅", str(path))

    baked = _baked_cli_path(content)
    if baked is None:
        _line(_INFO, "실행 파일", "훅에 절대 경로가 없어 PATH에 의존합니다.")
    elif Path(baked).exists():
        _line(_OK, "실행 파일", baked)
    else:
        _line(
            _FAIL,
            "실행 파일",
            f"{baked} 없음. 설치 경로가 바뀌었습니다. `commit-lint-ai init`을 다시 실행하세요.",
        )
        return False
    return True


def _baked_cli_path(hook_content: str) -> str | None:
    for line in hook_content.splitlines():
        if line.startswith("CMD="):
            value = line[4:].strip().strip('"')
            return value or None
    return None


def _report_config() -> Config:
    config = load_config()
    path = Path(CONFIG_FILENAME)
    if path.exists():
        _line(_OK, "설정", f"{CONFIG_FILENAME}")
    else:
        _line(_INFO, "설정", f"{CONFIG_FILENAME} 없음 (기본값 사용)")
    click.echo(f"{_DETAIL_INDENT}enabled                {config.enabled}")
    click.echo(f"{_DETAIL_INDENT}model                  {config.model}")
    click.echo(f"{_DETAIL_INDENT}min_description_length {config.min_description_length}")
    click.echo(f"{_DETAIL_INDENT}timeout                {config.timeout}s")
    click.echo(f"{_DETAIL_INDENT}language               {config.language}")
    scopes = ", ".join(config.scopes) if config.scopes else "(없음)"
    click.echo(f"{_DETAIL_INDENT}scopes                 {scopes}")
    return config


def _check_ollama(model: str) -> bool:
    models = list_models()
    if models is None:
        _line(_FAIL, "Ollama", "응답하지 않습니다. 설치되어 실행 중인지 확인하세요.")
        return False
    _line(_OK, "Ollama", f"모델 {len(models)}개 보유")

    if model in models or f"{model}:latest" in models:
        _line(_OK, "모델", model)
        return True
    available = ", ".join(models) if models else "(없음)"
    _line(_FAIL, "모델", f"{model} 없음. `ollama pull {model}` 필요. 보유: {available}")
    return False


@main.command()
def doctor() -> None:
    """설치 상태와 실행 환경을 진단한다."""
    click.echo("commit-lint-ai 진단")
    click.echo("")

    # 저장소가 아니면 훅 경로 자체를 알 수 없으므로 단축 평가로 건너뛴다.
    ok = _check_repository() is not None and _check_hook()
    config = _report_config()
    ok = _check_ollama(config.model) and ok

    click.echo("")
    if ok:
        click.echo("문제를 찾지 못했습니다.")
    else:
        click.echo(
            "위의 [!!] 항목을 확인하세요. 자세한 안내: "
            "https://github.com/mabyoungg/commit-lint-ai/blob/main/docs/troubleshooting.md"
        )
        raise SystemExit(1)
