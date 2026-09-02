from __future__ import annotations

import os
import shutil
import stat
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .config import Config, load_config
from .debug import debug
from .diff_analyzer import summarize_staged_changes
from .git import GitCommandError, resolve_git_dir
from .heuristic_filter import first_line, needs_llm_suggestion
from .llm_client import suggest_commit_message
from .prompt_io import tty_prompt

WATCHDOG_TIMEOUT = 90.0

# 설치된 훅이 우리 것인지 알아보는 표식. uninstall이 남의 훅을 지우지 않게 한다.
HOOK_MARKER = "commit-lint-ai check"


class HookInstallError(RuntimeError):
    """훅 설치가 실패했을 때 발생한다."""


class HookUninstallError(RuntimeError):
    """훅 제거가 실패했을 때 발생한다."""


@dataclass(frozen=True)
class InstallResult:
    """훅 설치 결과. 기존 훅을 백업했다면 그 경로도 함께 담는다."""

    hook_path: Path
    backup_path: Path | None = None


def read_hook(hook_path: Path) -> str:
    """설치된 훅 파일의 내용을 읽는다. 읽을 수 없으면 OSError를 그대로 올린다.

    표식만 찾으면 되므로 정확한 디코딩이 필요하지 않다. 깨진 바이트가 섞여 있어도
    실패하지 않도록 errors="replace"로 읽는다.
    """
    return hook_path.read_text(encoding="utf-8", errors="replace")


def is_our_hook(content: str) -> bool:
    """훅 스크립트 내용이 commit-lint-ai가 설치한 것인지 판단한다."""
    return HOOK_MARKER in content


def _resolve_cli_path() -> str | None:
    """지금 실행 중인 commit-lint-ai 실행 파일의 절대 경로를 찾는다.

    훅은 나중에(다른 쉘, GUI git 클라이언트, 다른 컴퓨터 등) 전혀 다른 PATH
    환경에서 실행되므로, install_hook 시점에 찾은 절대 경로를 훅에 박아둬야
    PATH 구성이 달라도 안정적으로 동작한다.
    """
    exe = shutil.which("commit-lint-ai")
    if exe is not None:
        return str(Path(exe).resolve())

    ext = ".exe" if sys.platform == "win32" else ""
    candidate = Path(sys.executable).resolve().parent / f"commit-lint-ai{ext}"
    return str(candidate) if candidate.exists() else None


def _build_hook_script() -> str:
    cli_path = _resolve_cli_path()
    cmd_line = f'CMD="{cli_path.replace(chr(92), "/")}"\n' if cli_path else 'CMD=""\n'
    return (
        "#!/bin/sh\n"
        f"{cmd_line}"
        'if [ -n "$CMD" ] && [ -x "$CMD" ]; then\n'
        '  "$CMD" check "$1"\n'
        "elif command -v commit-lint-ai >/dev/null 2>&1; then\n"
        '  commit-lint-ai check "$1"\n'
        "fi\n"
        "exit 0\n"
    )


def _next_backup_path(hook_path: Path) -> Path:
    """아직 쓰이지 않은 백업 경로를 고른다.

    이미 백업이 있으면 덮어쓰지 않고 번호를 붙인다. init을 여러 번 실행하더라도
    맨 처음 백업(진짜 원본일 가능성이 높은 쪽)이 사라져서는 안 되기 때문이다.
    """
    candidate = hook_path.with_name(f"{hook_path.name}.backup")
    counter = 1
    while candidate.exists():
        candidate = hook_path.with_name(f"{hook_path.name}.backup.{counter}")
        counter += 1
    return candidate


def _back_up_foreign_hook(hook_path: Path) -> Path | None:
    """다른 도구가 설치한 훅이 있으면 옆으로 옮기고 그 경로를 반환한다.

    husky나 commitlint의 훅을 말없이 날려버리면 사용자는 무엇이 사라졌는지조차
    알 수 없다. 설치를 거부하는 대신 백업해 두는 쪽을 택한 것은, 그렇게 하면
    아무것도 잃지 않으면서 init의 정상 경로도 막지 않기 때문이다. 우리가 설치한
    훅이면 되살릴 내용이 없으므로 백업하지 않는다.
    """
    if not hook_path.exists():
        return None

    try:
        content = read_hook(hook_path)
    except OSError as exc:
        raise HookInstallError(f"기존 훅 파일을 읽을 수 없습니다: {exc}") from exc

    if is_our_hook(content):
        return None

    backup_path = _next_backup_path(hook_path)
    try:
        hook_path.replace(backup_path)
    except OSError as exc:
        raise HookInstallError(
            f"기존 훅을 {backup_path}로 백업하지 못해 설치를 중단했습니다: {exc}"
        ) from exc
    return backup_path


def install_hook(cwd: str | None = None) -> InstallResult:
    """현재 저장소의 .git/hooks/commit-msg에 훅을 설치한다 (F1).

    다른 도구가 설치한 훅이 이미 있으면 덮어쓰지 않고 옆으로 백업한다.
    """
    try:
        git_dir = resolve_git_dir(cwd)
    except GitCommandError as exc:
        raise HookInstallError(str(exc)) from exc

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "commit-msg"

    backup_path = _back_up_foreign_hook(hook_path)

    hook_path.write_text(_build_hook_script(), encoding="utf-8", newline="\n")
    hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return InstallResult(hook_path=hook_path, backup_path=backup_path)


def hook_path_for(cwd: str | None = None) -> Path:
    """현재 저장소의 commit-msg 훅 경로를 반환한다 (존재 여부와 무관)."""
    return resolve_git_dir(cwd) / "hooks" / "commit-msg"


def uninstall_hook(cwd: str | None = None, *, force: bool = False) -> Path | None:
    """설치된 commit-msg 훅을 제거한다.

    다른 도구(husky, commitlint 등)가 설치한 훅을 실수로 지우지 않도록, 파일 안에
    우리 표식이 없으면 지우지 않고 예외를 던진다. `force=True`면 확인 없이 지운다.
    훅이 애초에 없으면 None을 반환한다.
    """
    try:
        hook_path = hook_path_for(cwd)
    except GitCommandError as exc:
        raise HookUninstallError(str(exc)) from exc

    if not hook_path.exists():
        return None

    if not force:
        try:
            content = read_hook(hook_path)
        except OSError as exc:
            raise HookUninstallError(f"훅 파일을 읽을 수 없습니다: {exc}") from exc
        if not is_our_hook(content):
            raise HookUninstallError(
                f"{hook_path}는 commit-lint-ai가 설치한 훅이 아닙니다. "
                "다른 도구의 훅일 수 있습니다. 그래도 지우려면 --force를 사용하세요."
            )

    try:
        hook_path.unlink()
    except OSError as exc:
        raise HookUninstallError(f"훅 파일을 지울 수 없습니다: {exc}") from exc
    return hook_path


def _replace_first_line(content: str, new_first_line: str) -> str:
    _, _, rest = content.partition("\n")
    return f"{new_first_line}\n{rest}" if rest else f"{new_first_line}\n"


def _indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(prefix + line for line in text.splitlines())


def decide_final_message(
    original_message: str,
    *,
    cwd: str | None = None,
    prompt: Callable[[str], str] = tty_prompt,
    echo: Callable[[str], None] = print,
    get_diff_summary: Callable[..., str] = summarize_staged_changes,
    get_suggestion: Callable[..., str | None] = suggest_commit_message,
    config: Config | None = None,
    is_interactive: Callable[[], bool] = lambda: sys.stdin.isatty(),
) -> str:
    """원본 커밋 메시지(첫 줄 기준)를 검사해 최종 메시지를 결정한다.

    설정 비활성화, 휴리스틱 통과, diff 조회 실패, LLM 제안 실패, 사용자 중단(EOF/Ctrl-C),
    stdin이 상호작용 불가능한 경우 등 어떤 경우에도 예외를 던지지 않고 원본 메시지로
    폴백한다 (F6, fail-open). stdin이 tty가 아니면(예: 일부 Windows 환경에서 git이 훅을
    실행할 때 stdin이 제대로 연결되지 않는 경우) 프롬프트를 띄웠다가 곧바로 EOF로
    사라지는 혼란스러운 UX 대신, 애초에 프롬프트를 띄우지 않고 조용히 원본으로 진행한다.
    """
    if config is None:
        config = load_config(cwd=cwd)

    if not config.enabled:
        debug("설정에서 비활성화됨 (.commitlintai.yml의 enabled: false)")
        return original_message

    if not needs_llm_suggestion(
        original_message, min_description_length=config.min_description_length
    ):
        debug(f"휴리스틱 통과 - 이미 충분히 구체적인 메시지로 판단함: {original_message!r}")
        return original_message

    if not is_interactive():
        debug("stdin이 터미널이 아니라 제안을 건너뜀 (CI, GUI git 클라이언트 등)")
        return original_message

    try:
        diff_summary = get_diff_summary(cwd=cwd)
    except GitCommandError as exc:
        debug(f"staged 변경을 읽을 수 없어 제안을 건너뜀: {exc}")
        return original_message

    suggestion = get_suggestion(
        diff_summary,
        original_message,
        model=config.model,
        timeout=config.timeout,
        language=config.language,
        scopes=config.scopes,
    )
    if not suggestion:
        debug("제안을 받지 못해 원본 메시지로 진행함")
        return original_message

    echo("commit-lint-ai: 커밋 메시지가 부실해 보입니다.")
    echo("  변경 요약:")
    echo(_indent(diff_summary))
    echo(f"  제안 메시지: {suggestion}")
    echo("  [Enter] 제안 채택   [e] 직접 수정   [s] 원본 그대로 진행")

    try:
        choice = prompt("> ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        echo("\ncommit-lint-ai: 입력을 받을 수 없어 원본 메시지로 진행합니다.")
        return original_message

    if choice == "s":
        return original_message
    if choice == "e":
        try:
            edited = prompt("메시지 입력: ").strip()
        except (EOFError, KeyboardInterrupt):
            echo("\ncommit-lint-ai: 입력을 받을 수 없어 원본 메시지로 진행합니다.")
            return original_message
        return edited or original_message

    return suggestion


def _arm_watchdog(deadline_seconds: float) -> None:
    """deadline_seconds 안에 프로세스가 정상 종료되지 않으면 강제로 종료시킨다.

    tty 프롬프트의 자체 timeout 등 다른 안전장치를 다 거치고도 알 수 없는 이유로
    멈추는 경우에 대비한 최후의 보루다. os._exit(0)은 어떤 정리 작업도 없이 즉시
    프로세스를 끝내지만, 이 시점까지 커밋 메시지 파일을 아직 건드리지 않았으므로
    원본 메시지 그대로 두고 종료 코드 0으로 끝나 커밋을 막지 않는다 (F6).
    """
    timer = threading.Timer(deadline_seconds, lambda: os._exit(0))
    timer.daemon = True
    timer.start()


def run_check(
    commit_msg_file: str | Path,
    *,
    cwd: str | None = None,
    prompt: Callable[[str], str] = tty_prompt,
    echo: Callable[[str], None] = print,
    get_diff_summary: Callable[..., str] = summarize_staged_changes,
    get_suggestion: Callable[..., str | None] = suggest_commit_message,
    config: Config | None = None,
    is_interactive: Callable[[], bool] = lambda: sys.stdin.isatty(),
    watchdog_seconds: float = WATCHDOG_TIMEOUT,
) -> None:
    """commit-msg 훅에서 호출되는 진입점. 항상 정상 종료해 커밋을 막지 않는다 (F6)."""
    _arm_watchdog(watchdog_seconds)
    path = Path(commit_msg_file)
    try:
        content = path.read_text(encoding="utf-8")
        original_message = first_line(content)
        final_message = decide_final_message(
            original_message,
            cwd=cwd,
            prompt=prompt,
            echo=echo,
            get_diff_summary=get_diff_summary,
            get_suggestion=get_suggestion,
            config=config,
            is_interactive=is_interactive,
        )
        if final_message != original_message:
            path.write_text(_replace_first_line(content, final_message), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - 어떤 오류든 커밋을 막지 않아야 한다 (F6)
        debug(f"처리 중 예외: {type(exc).__name__}: {exc}")
        echo(f"commit-lint-ai: 처리 중 오류가 발생해 원본 메시지로 진행합니다 ({exc})")
