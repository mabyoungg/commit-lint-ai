from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from commit_lint_ai.cli import main


def test_init_installs_hook_in_git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    result = runner.invoke(main, ["init"])

    assert result.exit_code == 0
    assert (tmp_path / ".git" / "hooks" / "commit-msg").exists()


def test_init_fails_outside_git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    result = runner.invoke(main, ["init"])

    assert result.exit_code != 0


def test_check_rewrites_message_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    msg_file = tmp_path / "COMMIT_EDITMSG"
    msg_file.write_text("feat: add refresh token rotation for expired sessions\n", encoding="utf-8")
    runner = CliRunner()

    result = runner.invoke(main, ["check", str(msg_file)])

    assert result.exit_code == 0
    assert "refresh token rotation" in msg_file.read_text(encoding="utf-8")
