"""훅 실행 중 실제 사용자 입력을 받아오는 터미널 입출력 계층.

git이 commit-msg 훅을 실행하는 경로에서는 터미널 종류에 따라 입력을 읽는 방법이
달라진다. 그 차이를 이 모듈 안에 가두고, 나머지 코드는 `tty_prompt` 하나만 쓴다.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys
import time

# 사용자가 자리를 비웠을 때 커밋을 언제까지고 붙잡지 않기 위한 상한. 너무 짧으면 제안을
# 읽고 판단하는 사이에 사라지고, 너무 길면 훅이 멈춘 것처럼 보인다.
TTY_PROMPT_TIMEOUT = 30.0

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

_READ_SCRIPTS = (_STDIN_READ_SCRIPT, _CONSOLE_READ_SCRIPT)


def _spawn_readers() -> list[subprocess.Popen[str]]:
    procs: list[subprocess.Popen[str]] = []
    for script in _READ_SCRIPTS:
        with contextlib.suppress(OSError):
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
    return procs


def _first_response(procs: list[subprocess.Popen[str]], timeout: float) -> str:
    """먼저 실제 입력을 뱉는 프로세스의 출력을 반환한다. 없으면 빈 문자열."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for proc in procs:
            if proc.poll() is None:
                continue
            output = proc.stdout.read() if proc.stdout else ""
            if output:
                return output
        time.sleep(0.05)
    return ""


def _terminate(procs: list[subprocess.Popen[str]]) -> None:
    for proc in procs:
        if proc.poll() is None:
            proc.kill()
        if proc.stdout:
            proc.stdout.close()


def tty_prompt(prompt_text: str, *, timeout: float = TTY_PROMPT_TIMEOUT) -> str:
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

    procs = _spawn_readers()
    if not procs:
        raise EOFError

    try:
        line = _first_response(procs, timeout)
    finally:
        _terminate(procs)

    if not line:
        raise EOFError
    return line.rstrip("\n")
