"""`commit-lint-ai doctor`가 수행하는 환경 진단.

훅이 조용히 동작하지 않을 때 원인을 짚어주는 것이 목적이라, 진단 자체가 예외로
죽어서는 안 된다. 각 검사는 실패를 결과로 바꿔 보고하고 다음 검사로 넘어간다.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path

import click

from .config import CONFIG_FILENAME, Config, load_config
from .git import GitCommandError, resolve_git_dir
from .installer import baked_cli_path, hook_path_for, is_our_hook, read_hook
from .llm_client import list_models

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

    baked = baked_cli_path(content)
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

    # `ollama list`는 태그를 붙여(`llama3.2:latest`) 돌려주지만 설정에는 태그 없이 적는 것이
    # 보통이라, 태그를 붙인 이름으로도 한 번 더 찾는다.
    if model in models or f"{model}:latest" in models:
        _line(_OK, "모델", model)
        return True
    available = ", ".join(models) if models else "(없음)"
    _line(_FAIL, "모델", f"{model} 없음. `ollama pull {model}` 필요. 보유: {available}")
    return False


def run_diagnostics() -> bool:
    """진단을 실행하고 결과를 출력한다. 문제가 없으면 True를 반환한다."""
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
    return ok
