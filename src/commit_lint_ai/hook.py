from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from .config import Config, load_config
from .diff_analyzer import GitCommandError, summarize_staged_changes
from .heuristic_filter import needs_llm_suggestion
from .llm_client import suggest_commit_message

TTY_PROMPT_TIMEOUT = 30.0
WATCHDOG_TIMEOUT = 90.0

# stdin을 그대로 읽는 방식. Git Bash(MinTTY)에서는 이 프로세스의 stdin이 실제 터미널까지
# 파이프로 제대로 연결되어 있어 이 방식이 동작한다.
_STDIN_READ_SCRIPT = (
    "import sys\n"
    "sys.stdout.reconfigure(encoding='utf-8')\n"
    "try:\n"
    "    line = sys.stdin.readline()\n"
    "except OSError:\n"
    "    line = ''\n"
    "sys.stdout.write(line)\n"
)

# 네이티브 콘솔 장치를 직접 여는 방식. PowerShell/cmd처럼 진짜 Win32 콘솔이 붙어 있을 때는
# 이 프로세스의 stdin이 실제 키보드와 연결되지 않는 경우가 있어, 콘솔 장치(CONIN$)를 직접
# 열어야 동작한다. MinTTY는 진짜 콘솔이 아니라 파이프 기반이라 이 방식으로는 화면에 보이지
# 않는 별도 콘솔이 열려버려 동작하지 않는다 — 그래서 stdin 방식과 함께 경쟁시킨다.
_CONSOLE_READ_SCRIPT = (
    "import sys\n"
    "sys.stdout.reconfigure(encoding='utf-8')\n"
    "try:\n"
    "    if sys.platform == 'win32':\n"
    "        tty_in = open('CONIN$', 'r', encoding='utf-8', errors='replace')\n"
    "    else:\n"
    "        tty_in = open('/dev/tty', 'r', encoding='utf-8', errors='replace')\n"
    "    line = tty_in.readline()\n"
    "except OSError:\n"
    "    line = ''\n"
    "sys.stdout.write(line)\n"
)


class HookInstallError(RuntimeError):
    """훅 설치가 실패했을 때 발생한다."""


def _tty_prompt(prompt_text: str, *, timeout: float = TTY_PROMPT_TIMEOUT) -> str:
    """실제 사용자 입력을 받는다. 터미널 종류에 따라 필요한 방식이 다르므로 두 가지를
    동시에 시도해 먼저 응답이 오는 쪽을 사용한다.

    git이 commit-msg 훅을 실행하는 경로(PowerShell/cmd → git.exe → MSYS의 sh.exe →
    이 프로그램으로 이어지는 체인)에서는 sys.stdin이 실제 키보드 입력과 연결되지 않는
    경우가 있다. 반면 Git Bash(MinTTY)는 네이티브 Win32 콘솔이 아니라 파이프 기반
    터미널이라, 콘솔 장치(CONIN$)를 직접 열면 화면에 보이지 않는 별도 콘솔이 생겨
    사용자의 실제 입력과 연결되지 않는다. 즉 한쪽 터미널에서 통하는 방식이 다른 쪽
    터미널에서는 안 통한다. 그래서 stdin 읽기와 콘솔 직접 열기를 별도 프로세스로 동시에
    시작해 두고, 둘 중 먼저 실제로 응답이 오는 쪽 결과를 사용한다.

    어느 쪽도 timeout 안에 응답하지 않으면(예: 응답할 사람이 없는 CI/스크립트 환경)
    모두 강제 종료하고 EOFError로 간주해 절대 무한정 대기하지 않는다 (F6, fail-open).
    """
    sys.stdout.write(prompt_text)
    sys.stdout.flush()

    procs: list[subprocess.Popen[str]] = []
    for script in (_STDIN_READ_SCRIPT, _CONSOLE_READ_SCRIPT):
        try:
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-c", script],
                    stdin=None,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                )
            )
        except OSError:
            pass

    if not procs:
        raise EOFError

    line = ""
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            for proc in procs:
                if proc.poll() is not None:
                    output = proc.stdout.read() if proc.stdout else ""
                    if output:
                        line = output
                        break
            if line:
                break
            time.sleep(0.05)
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
            if proc.stdout:
                proc.stdout.close()

    if not line:
        raise EOFError
    return line.rstrip("\n")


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
    prompt: Callable[[str], str] = _tty_prompt,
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
        return original_message

    if not needs_llm_suggestion(
        original_message, min_description_length=config.min_description_length
    ):
        return original_message

    if not is_interactive():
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
    prompt: Callable[[str], str] = _tty_prompt,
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
        original_message = _first_line(content)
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
        echo(f"commit-lint-ai: 처리 중 오류가 발생해 원본 메시지로 진행합니다 ({exc})")
