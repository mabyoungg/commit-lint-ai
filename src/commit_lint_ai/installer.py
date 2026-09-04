"""commit-msg 훅의 설치와 제거.

커밋할 때마다 실행되는 판단 로직(`hook.py`)과 달리, 이 모듈은 사람이 `init`이나
`uninstall`을 칠 때만 동작한다. 둘이 공유하는 것은 훅 표식 하나뿐이라 파일을 나눴다.
"""

from __future__ import annotations

import shutil
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from .git import GitCommandError, resolve_git_dir

# 설치된 훅이 우리 것인지 알아보는 표식. 세 곳에서 쓴다 — init은 남의 훅을 덮어쓰는 대신
# 백업할지 판단하고, uninstall은 남의 훅을 지우지 않으며, doctor는 설치 상태를 확인한다.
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
    """훅으로 설치할 셸 스크립트를 만든다.

    설치 시점의 절대 경로를 먼저 시도하고, 그 경로가 사라졌으면 PATH를 뒤지고, 둘 다
    실패하면 아무것도 하지 않는다. 마지막 `exit 0`이 fail-open의 첫 번째 층이다 (F6).
    """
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


def baked_cli_path(hook_content: str) -> str | None:
    """훅 스크립트에 박아둔 실행 파일 절대 경로를 되읽는다.

    `_build_hook_script`가 쓴 형식을 되돌리는 함수이므로 그 옆에 둔다. 떨어뜨려 놓으면
    스크립트 형식을 바꿀 때 이쪽만 남아 조용히 어긋난다.
    """
    for line in hook_content.splitlines():
        if line.startswith("CMD="):
            value = line[4:].strip().strip(chr(34))
            return value or None
    return None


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


def hook_path_for(cwd: str | None = None) -> Path:
    """현재 저장소의 commit-msg 훅 경로를 반환한다 (존재 여부와 무관)."""
    return resolve_git_dir(cwd) / "hooks" / "commit-msg"


def install_hook(cwd: str | None = None) -> InstallResult:
    """현재 저장소의 .git/hooks/commit-msg에 훅을 설치한다 (F1).

    다른 도구가 설치한 훅이 이미 있으면 덮어쓰지 않고 옆으로 백업한다.
    """
    try:
        hook_path = hook_path_for(cwd)
    except GitCommandError as exc:
        raise HookInstallError(str(exc)) from exc

    hook_path.parent.mkdir(parents=True, exist_ok=True)

    backup_path = _back_up_foreign_hook(hook_path)

    hook_path.write_text(_build_hook_script(), encoding="utf-8", newline="\n")
    hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return InstallResult(hook_path=hook_path, backup_path=backup_path)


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
