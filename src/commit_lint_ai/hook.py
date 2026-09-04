"""커밋 시점에 최종 커밋 메시지를 결정한다.

`installer.py`가 설치한 훅이 매 커밋마다 이 모듈의 `run_check`를 부른다. 커밋 경로
한가운데에서 도는 코드라, 어떤 실패도 커밋을 막지 않도록 모든 경로가 원본 메시지로
폴백하고 종료 코드 0으로 끝난다 (F6).
"""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from .config import Config, load_config
from .debug import debug
from .diff_analyzer import summarize_staged_changes
from .git import GitCommandError
from .heuristic_filter import first_line, needs_llm_suggestion
from .llm_client import suggest_commit_message
from .prompt_io import tty_prompt

# 다른 모든 안전장치를 통과하고도 멈춘 경우를 위한 최후의 상한. LLM 타임아웃(기본 10초)과
# 프롬프트 타임아웃(30초)을 합친 것보다 넉넉해야 한다. 둘 중 하나를 크게 늘린다면 이 값도
# 함께 늘려야 하며, 그러지 않으면 정상적으로 기다리는 중에 워치독이 먼저 끊어버린다.
WATCHDOG_TIMEOUT = 90.0


def _replace_first_line(content: str, new_first_line: str) -> str:
    _, _, rest = content.partition("\n")
    return f"{new_first_line}\n{rest}" if rest else f"{new_first_line}\n"


def _indent(text: str, prefix: str = "    ") -> str:
    return "\n".join(prefix + line for line in text.splitlines())


def _ask(prompt: Callable[[str], str], echo: Callable[[str], None], question: str) -> str | None:
    """사용자에게 한 줄 묻는다. 입력을 받을 수 없으면 알리고 None을 반환한다.

    EOF와 Ctrl-C는 오류가 아니라 '사용자가 답할 수 없거나 답하지 않기로 했다'는 뜻이고,
    그 경우 원본 메시지로 진행하는 것이 이 도구의 기본 동작이다 (F6).
    """
    try:
        return prompt(question).strip()
    except (EOFError, KeyboardInterrupt):
        echo("\ncommit-lint-ai: 입력을 받을 수 없어 원본 메시지로 진행합니다.")
        return None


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

    choice = _ask(prompt, echo, "> ")
    if choice is None:
        return original_message
    choice = choice.lower()

    if choice == "s":
        return original_message
    if choice == "e":
        # 빈 입력도 None(입력 불가)도 원본 유지로 귀결된다.
        return _ask(prompt, echo, "메시지 입력: ") or original_message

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
