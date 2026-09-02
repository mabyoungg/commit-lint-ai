from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from commit_lint_ai import diagnostics as diagnostics_module
from commit_lint_ai.cli import main


def _stub_models(monkeypatch: pytest.MonkeyPatch, models: list[str] | None) -> None:
    monkeypatch.setattr(diagnostics_module, "list_models", lambda **_kwargs: models)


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
