from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Callable

from .config import Config, load_config
from .diff_analyzer import GitCommandError, summarize_staged_changes
from .heuristic_filter import needs_llm_suggestion
from .llm_client import suggest_commit_message


class HookInstallError(RuntimeError):
    """훅 설치가 실패했을 때 발생한다."""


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


def _resolve_git_dir(cwd: str | None = None) -> Path:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-dir"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise GitCommandError("git 저장소를 찾을 수 없습니다") from exc

    git_dir = Path(result.stdout.strip())
    if not git_dir.is_absolute():
        git_dir = Path(cwd or ".") / git_dir
    return git_dir


def install_hook(cwd: str | None = None) -> Path:
    """현재 저장소의 .git/hooks/commit-msg에 훅을 설치한다 (F1)."""
    try:
        git_dir = _resolve_git_dir(cwd)
    except GitCommandError as exc:
        raise HookInstallError(str(exc)) from exc

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "commit-msg"
    hook_path.write_text(_build_hook_script(), encoding="utf-8", newline="\n")
    hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return hook_path


def _replace_first_line(content: str, new_first_line: str) -> str:
    _, _, rest = content.partition("\n")
    return f"{new_first_line}\n{rest}" if rest else f"{new_first_line}\n"


def _first_line(content: str) -> str:
    stripped = content.strip()
    return stripped.splitlines()[0] if stripped else ""


def _indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(prefix + line for line in text.splitlines())


def decide_final_message(
    original_message: str,
    *,
    cwd: str | None = None,
    prompt: Callable[[str], str] = input,
    echo: Callable[[str], None] = print,
    get_diff_summary: Callable[..., str] = summarize_staged_changes,
    get_suggestion: Callable[..., str | None] = suggest_commit_message,
    config: Config | None = None,
) -> str:
    """원본 커밋 메시지(첫 줄 기준)를 검사해 최종 메시지를 결정한다.

    설정 비활성화, 휴리스틱 통과, diff 조회 실패, LLM 제안 실패, 사용자 중단(EOF/Ctrl-C) 등
    어떤 경우에도 예외를 던지지 않고 원본 메시지로 폴백한다 (F6, fail-open).
    """
    if config is None:
        config = load_config(cwd=cwd)

    if not config.enabled:
        return original_message

    if not needs_llm_suggestion(
        original_message, min_description_length=config.min_description_length
    ):
        return original_message

    try:
        diff_summary = get_diff_summary(cwd=cwd)
    except GitCommandError:
        return original_message

    suggestion = get_suggestion(diff_summary, original_message, model=config.model)
    if not suggestion:
        return original_message

    echo("commit-lint-ai: 커밋 메시지가 부실해 보입니다.")
    echo("  변경 요약:")
    echo(_indent(diff_summary))
    echo(f"  제안 메시지: {suggestion}")
    echo("  [Enter] 제안 채택   [e] 직접 수정   [s] 원본 그대로 진행")

    try:
        choice = prompt("> ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return original_message

    if choice == "s":
        return original_message
    if choice == "e":
        try:
            edited = prompt("메시지 입력: ").strip()
        except (EOFError, KeyboardInterrupt):
            return original_message
        return edited or original_message

    return suggestion


def run_check(
    commit_msg_file: str | Path,
    *,
    cwd: str | None = None,
    prompt: Callable[[str], str] = input,
    echo: Callable[[str], None] = print,
    get_diff_summary: Callable[..., str] = summarize_staged_changes,
    get_suggestion: Callable[..., str | None] = suggest_commit_message,
    config: Config | None = None,
) -> None:
    """commit-msg 훅에서 호출되는 진입점. 항상 정상 종료해 커밋을 막지 않는다 (F6)."""
    path = Path(commit_msg_file)
    try:
        content = path.read_text(encoding="utf-8")
        original_message = _first_line(content)
        final_message = decide_final_message(
            original_message,
            cwd=cwd,
            prompt=prompt,
            echo=echo,
            get_diff_summary=get_diff_summary,
            get_suggestion=get_suggestion,
            config=config,
        )
        if final_message != original_message:
            path.write_text(_replace_first_line(content, final_message), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - 어떤 오류든 커밋을 막지 않아야 한다 (F6)
        echo(f"commit-lint-ai: 처리 중 오류가 발생해 원본 메시지로 진행합니다 ({exc})")
