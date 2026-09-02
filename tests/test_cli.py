from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from commit_lint_ai import cli as cli_module
from commit_lint_ai.cli import main


def test_init_installs_hook_in_git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    result = runner.invoke(main, ["init", "--no-warm-up"])

    assert result.exit_code == 0
    assert (tmp_path / ".git" / "hooks" / "commit-msg").exists()


def test_init_warms_up_model_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    calls: list[dict] = []
    monkeypatch.setattr(
        cli_module,
        "warm_up_model",
        lambda **kwargs: calls.append(kwargs) or True,
    )
    runner = CliRunner()

    result = runner.invoke(main, ["init"])

    assert result.exit_code == 0
    assert calls == [{"model": "llama3.2"}]
    assert "예열 완료" in result.output


def test_init_skips_warm_up_when_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)

    def fail_if_called(**_kwargs):
        raise AssertionError("should not be called")

    monkeypatch.setattr(cli_module, "warm_up_model", fail_if_called)
    runner = CliRunner()

    result = runner.invoke(main, ["init", "--no-warm-up"])

    assert result.exit_code == 0


def test_init_reports_warm_up_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli_module, "warm_up_model", lambda **_kwargs: False)
    runner = CliRunner()

    result = runner.invoke(main, ["init"])

    assert result.exit_code == 0
    assert "예열에 실패" in result.output


def test_init_reports_backed_up_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """다른 도구의 훅을 백업했다면 사용자가 그 사실을 알아야 한다."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    hook_path = tmp_path / ".git" / "hooks" / "commit-msg"
    hook_path.parent.mkdir(parents=True, exist_ok=True)
    hook_path.write_text(
        "#!/bin/sh" + chr(10) + "npx commitlint --edit $1" + chr(10), encoding="utf-8"
    )

    result = CliRunner().invoke(main, ["init", "--no-warm-up"])

    assert result.exit_code == 0
    assert "commit-msg.backup" in result.output
    assert (tmp_path / ".git" / "hooks" / "commit-msg.backup").exists()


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


# --- uninstall -----------------------------------------------------------


def test_uninstall_removes_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    runner.invoke(main, ["init", "--no-warm-up"])

    result = runner.invoke(main, ["uninstall"])

    assert result.exit_code == 0
    assert not (tmp_path / ".git" / "hooks" / "commit-msg").exists()


def test_uninstall_reports_when_nothing_to_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(main, ["uninstall"])

    assert result.exit_code == 0
    assert "제거할 훅이 없습니다" in result.output


def test_uninstall_refuses_foreign_hook_without_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    hook_path = tmp_path / ".git" / "hooks" / "commit-msg"
    hook_path.write_text('#!/bin/sh\nnpx commitlint --edit "$1"\n', encoding="utf-8")

    result = CliRunner().invoke(main, ["uninstall"])

    assert result.exit_code != 0
    assert hook_path.exists()
    assert "--force" in result.output


# --- doctor --------------------------------------------------------------


def _stub_models(monkeypatch: pytest.MonkeyPatch, models: list[str] | None) -> None:
    monkeypatch.setattr(cli_module, "list_models", lambda **_kwargs: models)


def test_doctor_reports_healthy_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    _stub_models(monkeypatch, ["llama3.2:latest"])
    runner = CliRunner()
    runner.invoke(main, ["init", "--no-warm-up"])

    result = runner.invoke(main, ["doctor"])

    assert result.exit_code == 0
    assert "문제를 찾지 못했습니다" in result.output


def test_doctor_flags_missing_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    _stub_models(monkeypatch, ["llama3.2:latest"])

    result = CliRunner().invoke(main, ["doctor"])

    assert result.exit_code == 1
    assert "commit-lint-ai init" in result.output


def test_doctor_flags_unreachable_ollama(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """모델 목록이 None이면 'Ollama가 응답하지 않음'이고, 빈 목록과 구분되어야 한다."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    _stub_models(monkeypatch, None)
    runner = CliRunner()
    runner.invoke(main, ["init", "--no-warm-up"])

    result = runner.invoke(main, ["doctor"])

    assert result.exit_code == 1
    assert "Ollama" in result.output


def test_doctor_flags_missing_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    _stub_models(monkeypatch, ["mistral:latest"])
    runner = CliRunner()
    runner.invoke(main, ["init", "--no-warm-up"])

    result = runner.invoke(main, ["doctor"])

    assert result.exit_code == 1
    assert "ollama pull llama3.2" in result.output


def test_doctor_reports_configured_values(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".commitlintai.yml").write_text(
        "model: qwen2.5-coder\ntimeout: 30\n", encoding="utf-8"
    )
    _stub_models(monkeypatch, ["qwen2.5-coder:latest"])
    runner = CliRunner()
    runner.invoke(main, ["init", "--no-warm-up"])

    result = runner.invoke(main, ["doctor"])

    assert result.exit_code == 0
    assert "qwen2.5-coder" in result.output
    assert "30.0s" in result.output


def test_doctor_fails_outside_git_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    _stub_models(monkeypatch, ["llama3.2:latest"])

    result = CliRunner().invoke(main, ["doctor"])

    assert result.exit_code == 1
    assert "git 저장소가 아닙니다" in result.output


def test_doctor_reports_configured_scopes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".commitlintai.yml").write_text("scopes: [auth, api]" + chr(10), encoding="utf-8")
    _stub_models(monkeypatch, ["llama3.2:latest"])
    runner = CliRunner()
    runner.invoke(main, ["init", "--no-warm-up"])

    result = runner.invoke(main, ["doctor"])

    assert result.exit_code == 0
    assert "auth, api" in result.output


def test_doctor_reports_unreadable_hook_instead_of_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """진단 명령이 트레이스백을 뱉고 죽으면 진단이 되지 않는다."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.chdir(tmp_path)
    # 훅 경로를 디렉터리로 만들면 어느 플랫폼에서나 읽기가 실패한다.
    (tmp_path / ".git" / "hooks" / "commit-msg").mkdir(parents=True, exist_ok=True)
    _stub_models(monkeypatch, ["llama3.2:latest"])

    result = CliRunner().invoke(main, ["doctor"])

    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "읽을 수 없습니다" in result.output
