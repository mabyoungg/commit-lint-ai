from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from commit_lint_ai.config import Config
from commit_lint_ai.diff_analyzer import GitCommandError
from commit_lint_ai.hook import (
    HOOK_MARKER,
    HookInstallError,
    HookUninstallError,
    decide_final_message,
    hook_path_for,
    install_hook,
    is_our_hook,
    read_hook,
    run_check,
    uninstall_hook,
)


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def make_echo():
    lines: list[str] = []
    return lines, lines.append


def make_prompt(*answers: str):
    remaining = list(answers)

    def _prompt(_message: str) -> str:
        return remaining.pop(0)

    return _prompt


# --- install_hook -----------------------------------------------------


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


# --- decide_final_message ----------------------------------------------


def test_decide_final_message_skips_llm_for_good_message() -> None:
    calls = []

    def fail_if_called(*_args, **_kwargs):
        calls.append(True)
        raise AssertionError("should not be called")

    result = decide_final_message(
        "feat: add refresh token rotation for expired sessions",
        get_diff_summary=fail_if_called,
        get_suggestion=fail_if_called,
    )

    assert result == "feat: add refresh token rotation for expired sessions"
    assert calls == []


def test_decide_final_message_falls_back_when_diff_unavailable() -> None:
    def raise_git_error(*_args, **_kwargs):
        raise GitCommandError("not a repo")

    result = decide_final_message("fix", get_diff_summary=raise_git_error)

    assert result == "fix"


def test_decide_final_message_falls_back_when_no_suggestion() -> None:
    result = decide_final_message(
        "fix",
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=lambda *_args, **_kwargs: None,
    )

    assert result == "fix"


def test_decide_final_message_accepts_suggestion_on_enter() -> None:
    _, echo = make_echo()

    result = decide_final_message(
        "fix",
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=lambda *_args, **_kwargs: "fix: handle expired session tokens",
        prompt=make_prompt(""),
        echo=echo,
        is_interactive=lambda: True,
    )

    assert result == "fix: handle expired session tokens"


def test_decide_final_message_keeps_original_on_skip() -> None:
    result = decide_final_message(
        "fix",
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=lambda *_args, **_kwargs: "fix: handle expired session tokens",
        prompt=make_prompt("s"),
        echo=lambda _msg: None,
        is_interactive=lambda: True,
    )

    assert result == "fix"


def test_decide_final_message_uses_manual_edit() -> None:
    result = decide_final_message(
        "fix",
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=lambda *_args, **_kwargs: "fix: handle expired session tokens",
        prompt=make_prompt("e", "fix: my own message"),
        echo=lambda _msg: None,
        is_interactive=lambda: True,
    )

    assert result == "fix: my own message"


def test_decide_final_message_falls_back_on_eof() -> None:
    def raise_eof(_message: str) -> str:
        raise EOFError

    lines, echo = make_echo()

    result = decide_final_message(
        "fix",
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=lambda *_args, **_kwargs: "fix: handle expired session tokens",
        prompt=raise_eof,
        echo=echo,
        is_interactive=lambda: True,
    )

    assert result == "fix"
    assert any("입력을 받을 수 없어" in line for line in lines)


def test_decide_final_message_skips_prompt_when_stdin_not_interactive() -> None:
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("should not be called")

    result = decide_final_message(
        "fix",
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=fail_if_called,
        prompt=fail_if_called,
        is_interactive=lambda: False,
    )

    assert result == "fix"


def test_decide_final_message_skips_everything_when_disabled() -> None:
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("should not be called")

    result = decide_final_message(
        "fix",
        config=Config(enabled=False),
        get_diff_summary=fail_if_called,
        get_suggestion=fail_if_called,
    )

    assert result == "fix"


def test_decide_final_message_uses_configured_min_description_length() -> None:
    result = decide_final_message(
        "fix: short",
        config=Config(min_description_length=100),
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=lambda *_args, **_kwargs: "fix: a longer suggested message",
        prompt=make_prompt(""),
        echo=lambda _msg: None,
        is_interactive=lambda: True,
    )

    assert result == "fix: a longer suggested message"


def test_decide_final_message_passes_configured_model_and_timeout_to_suggestion() -> None:
    received: dict = {}

    def fake_suggestion(diff_summary, original_message, **kwargs):
        received.update(kwargs)
        return "fix: suggestion"

    decide_final_message(
        "fix",
        config=Config(model="qwen2.5-coder", timeout=42.0),
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=fake_suggestion,
        prompt=make_prompt(""),
        echo=lambda _msg: None,
        is_interactive=lambda: True,
    )

    assert received["model"] == "qwen2.5-coder"
    assert received["timeout"] == 42.0


# --- run_check -----------------------------------------------------------


def test_run_check_rewrites_first_line_when_accepted(tmp_path: Path) -> None:
    msg_file = tmp_path / "COMMIT_EDITMSG"
    msg_file.write_text("fix\n\n# comment line kept as-is\n", encoding="utf-8")

    run_check(
        msg_file,
        prompt=make_prompt(""),
        echo=lambda _msg: None,
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=lambda *_args, **_kwargs: "fix: handle expired session tokens",
        is_interactive=lambda: True,
    )

    content = msg_file.read_text(encoding="utf-8")
    assert content == "fix: handle expired session tokens\n\n# comment line kept as-is\n"


def test_run_check_leaves_file_untouched_when_message_is_good(tmp_path: Path) -> None:
    msg_file = tmp_path / "COMMIT_EDITMSG"
    original = "feat: add refresh token rotation for expired sessions\n"
    msg_file.write_text(original, encoding="utf-8")

    run_check(msg_file, echo=lambda _msg: None)

    assert msg_file.read_text(encoding="utf-8") == original


def test_run_check_never_raises_on_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"

    run_check(missing, echo=lambda _msg: None)


def test_run_check_watchdog_forces_exit_when_everything_else_hangs(tmp_path: Path) -> None:
    """다른 모든 안전장치(EOF 처리, tty 프롬프트 자체 timeout 등)를 다 우회해서 뭔가
    계속 멈춰 있는 최악의 상황을 흉내낸다. 프로세스 전체를 강제 종료하는 워치독이므로
    현재 테스트 프로세스를 죽이지 않도록 별도 서브프로세스에서 실행해 검증한다."""
    msg_file = tmp_path / "MSG"
    msg_file.write_text("fix\n", encoding="utf-8")

    script = f"""
from commit_lint_ai.hook import run_check

def hang_forever(_message):
    import time
    time.sleep(3600)

run_check(
    {str(msg_file)!r},
    prompt=hang_forever,
    echo=lambda _m: None,
    get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
    get_suggestion=lambda *_a, **_kw: "fix: suggestion",
    is_interactive=lambda: True,
    watchdog_seconds=1.0,
)
print("reached end")
"""

    result = subprocess.run(
        [sys.executable, "-c", script],
        timeout=10,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "reached end" not in result.stdout


# --- install_hook: 기존 훅 보호 ------------------------------------------


FOREIGN_HOOK = '#!/bin/sh\nnpx commitlint --edit "$1"\n'


def _write_foreign_hook(git_repo: Path) -> Path:
    hook_path = git_repo / ".git" / "hooks" / "commit-msg"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    hook_path.write_text(FOREIGN_HOOK, encoding="utf-8")
    return hook_path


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


# --- uninstall_hook -----------------------------------------------------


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


def test_decide_final_message_passes_configured_language_to_suggestion() -> None:
    received: dict = {}

    def fake_suggestion(diff_summary, original_message, **kwargs):
        received.update(kwargs)
        return "fix: 잠긴 계정의 로그인 거부"

    decide_final_message(
        "fix",
        config=Config(language="ko"),
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=fake_suggestion,
        prompt=make_prompt(""),
        echo=lambda _msg: None,
        is_interactive=lambda: True,
    )

    assert received["language"] == "ko"


def test_decide_final_message_passes_configured_scopes_to_suggestion() -> None:
    received: dict = {}

    def fake_suggestion(diff_summary, original_message, **kwargs):
        received.update(kwargs)
        return "fix(auth): reject locked users"

    decide_final_message(
        "fix",
        config=Config(scopes=("auth", "api")),
        get_diff_summary=lambda **_kwargs: "modified: a.py (+1/-0)",
        get_suggestion=fake_suggestion,
        prompt=make_prompt(""),
        echo=lambda _msg: None,
        is_interactive=lambda: True,
    )

    assert received["scopes"] == ("auth", "api")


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
