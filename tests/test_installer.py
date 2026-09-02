from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from commit_lint_ai.installer import (
    HOOK_MARKER,
    HookInstallError,
    HookUninstallError,
    hook_path_for,
    install_hook,
    is_our_hook,
    read_hook,
    uninstall_hook,
)


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


FOREIGN_HOOK = '#!/bin/sh\nnpx commitlint --edit "$1"\n'


def _write_foreign_hook(git_repo: Path) -> Path:
    hook_path = git_repo / ".git" / "hooks" / "commit-msg"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    hook_path.write_text(FOREIGN_HOOK, encoding="utf-8")
    return hook_path


def test_install_hook_creates_commit_msg_hook(git_repo: Path) -> None:
    result = install_hook(cwd=str(git_repo))

    assert result.hook_path == git_repo / ".git" / "hooks" / "commit-msg"
    assert result.backup_path is None
    content = result.hook_path.read_text(encoding="utf-8")
    assert 'commit-lint-ai check "$1"' in content


def test_install_hook_raises_outside_git_repo(tmp_path: Path) -> None:
    with pytest.raises(HookInstallError):
        install_hook(cwd=str(tmp_path))


def test_install_hook_bakes_in_absolute_path_and_falls_back_to_path(git_repo: Path) -> None:
    content = install_hook(cwd=str(git_repo)).hook_path.read_text(encoding="utf-8")

    assert 'CMD="' in content
    assert "command -v commit-lint-ai" in content
    assert content.strip().endswith("exit 0")


def test_installed_hook_never_blocks_commit_when_tool_is_unreachable(git_repo: Path) -> None:
    """git이 실제로 commit-msg 훅을 실행하는 경로를 재현한다: 설치 시 훅에 박아둔 절대경로가
    더 이상 존재하지 않고, PATH에도 commit-lint-ai가 없는 최악의 상황에서도 훅 스크립트 자체가
    항상 exit 0으로 끝나 커밋을 막지 않아야 한다 (F6)."""
    sh = shutil.which("sh")
    if sh is None:
        pytest.skip("POSIX sh를 찾을 수 없어 이 플랫폼에서는 검증할 수 없음")

    hook_path = install_hook(cwd=str(git_repo)).hook_path
    lines = hook_path.read_text(encoding="utf-8").splitlines()
    lines[1] = 'CMD="/nonexistent/commit-lint-ai"'
    hook_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    msg_file = git_repo / "MSG"
    msg_file.write_text("fix\n", encoding="utf-8")

    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sh)  # commit-lint-ai가 있을 수 없는 PATH

    result = subprocess.run(
        [sh, str(hook_path), str(msg_file)],
        cwd=str(git_repo),
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0


def test_install_hook_backs_up_another_tools_hook(git_repo: Path) -> None:
    """husky나 commitlint의 훅을 말없이 날려버려서는 안 된다."""
    _write_foreign_hook(git_repo)

    result = install_hook(cwd=str(git_repo))

    assert result.backup_path == git_repo / ".git" / "hooks" / "commit-msg.backup"
    assert result.backup_path.read_text(encoding="utf-8") == FOREIGN_HOOK
    assert HOOK_MARKER in result.hook_path.read_text(encoding="utf-8")


def test_install_hook_does_not_back_up_its_own_hook(git_repo: Path) -> None:
    """재설치는 흔한 동작이므로 백업 파일이 쌓여서는 안 된다."""
    install_hook(cwd=str(git_repo))

    result = install_hook(cwd=str(git_repo))

    assert result.backup_path is None
    assert not (git_repo / ".git" / "hooks" / "commit-msg.backup").exists()


def test_install_hook_keeps_earlier_backups(git_repo: Path) -> None:
    """백업이 이미 있으면 덮어쓰지 않는다. 맨 처음 백업이 진짜 원본일 가능성이 높다."""
    _write_foreign_hook(git_repo)
    install_hook(cwd=str(git_repo))
    _write_foreign_hook(git_repo)

    result = install_hook(cwd=str(git_repo))

    assert result.backup_path == git_repo / ".git" / "hooks" / "commit-msg.backup.1"
    assert (git_repo / ".git" / "hooks" / "commit-msg.backup").exists()


def test_install_hook_preserves_backup_contents_byte_for_byte(git_repo: Path) -> None:
    hook_path = git_repo / ".git" / "hooks" / "commit-msg"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    original = b"#!/bin/sh\r\n# \xed\x95\x9c\xea\xb8\x80 \xec\xa3\xbc\xec\x84\x9d\r\nexit 0\r\n"
    hook_path.write_bytes(original)

    result = install_hook(cwd=str(git_repo))

    assert result.backup_path is not None
    assert result.backup_path.read_bytes() == original


def test_uninstall_hook_removes_installed_hook(git_repo: Path) -> None:
    hook_path = install_hook(cwd=str(git_repo)).hook_path

    removed = uninstall_hook(cwd=str(git_repo))

    assert removed == hook_path
    assert not hook_path.exists()


def test_uninstall_hook_returns_none_when_nothing_installed(git_repo: Path) -> None:
    assert uninstall_hook(cwd=str(git_repo)) is None


def test_uninstall_hook_refuses_to_delete_another_tools_hook(git_repo: Path) -> None:
    """husky나 commitlint가 설치한 훅을 실수로 지워서는 안 된다."""
    hook_path = git_repo / ".git" / "hooks" / "commit-msg"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    hook_path.write_text('#!/bin/sh\nnpx commitlint --edit "$1"\n', encoding="utf-8")

    with pytest.raises(HookUninstallError):
        uninstall_hook(cwd=str(git_repo))

    assert hook_path.exists()


def test_uninstall_hook_deletes_foreign_hook_when_forced(git_repo: Path) -> None:
    hook_path = git_repo / ".git" / "hooks" / "commit-msg"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    hook_path.write_text('#!/bin/sh\nnpx commitlint --edit "$1"\n', encoding="utf-8")

    removed = uninstall_hook(cwd=str(git_repo), force=True)

    assert removed == hook_path
    assert not hook_path.exists()


def test_uninstall_hook_raises_outside_git_repo(tmp_path: Path) -> None:
    with pytest.raises(HookUninstallError):
        uninstall_hook(cwd=str(tmp_path))


def test_hook_path_for_points_at_commit_msg_hook(git_repo: Path) -> None:
    assert hook_path_for(cwd=str(git_repo)) == git_repo / ".git" / "hooks" / "commit-msg"


def test_is_our_hook_recognises_the_installed_script(git_repo: Path) -> None:
    content = read_hook(install_hook(cwd=str(git_repo)).hook_path)

    assert is_our_hook(content) is True


def test_is_our_hook_rejects_another_tools_script() -> None:
    assert is_our_hook("#!/bin/sh" + chr(10) + 'npx commitlint --edit "$1"') is False


def test_read_hook_raises_oserror_when_unreadable(git_repo: Path) -> None:
    """호출 측이 각자의 오류로 감쌀 수 있도록 OSError를 그대로 올린다."""
    hook_path = git_repo / ".git" / "hooks" / "commit-msg"
    hook_path.mkdir(parents=True, exist_ok=True)

    with pytest.raises(OSError):
        read_hook(hook_path)
