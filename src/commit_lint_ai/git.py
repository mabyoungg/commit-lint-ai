"""git 명령 실행 공통 처리.

git을 부르는 곳이 여러 모듈에 흩어져 있어, 인코딩 처리와 실패 표현을 여기 한곳에
모아 둔다.
"""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitCommandError(RuntimeError):
    """git 명령 실행이 실패했을 때 발생한다."""


def run_git(args: list[str], cwd: str | None = None) -> str:
    """git 명령을 실행하고 stdout을 반환한다.

    git이 없거나 명령이 실패하면 GitCommandError로 통일해 올린다. 호출자는 이
    예외 하나만 처리하면 되고, 커밋 경로에서는 이를 잡아 원본 메시지로 폴백한다
    (F6, fail-open).

    git의 출력은 UTF-8이므로 명시적으로 UTF-8로 디코딩한다. 지정하지 않으면 Windows
    에서는 로케일 코드페이지(예: cp949)로 디코딩을 시도해, 한글이 들어간 경로나 diff
    내용에서 UnicodeDecodeError로 실패한다. 깨진 바이트가 섞여 있더라도 커밋을
    방해해서는 안 되므로 errors="replace"로 읽는다.
    """
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise GitCommandError(f"git {' '.join(args)} failed") from exc
    return result.stdout


def resolve_git_dir(cwd: str | None = None) -> Path:
    """현재 저장소의 .git 디렉터리 절대 경로를 반환한다."""
    try:
        output = run_git(["rev-parse", "--git-dir"], cwd=cwd)
    except GitCommandError as exc:
        raise GitCommandError("git 저장소를 찾을 수 없습니다") from exc

    git_dir = Path(output.strip())
    if not git_dir.is_absolute():
        git_dir = Path(cwd or ".") / git_dir
    return git_dir
