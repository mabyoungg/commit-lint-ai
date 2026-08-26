from __future__ import annotations

import pytest

from commit_lint_ai.debug import ENV_VAR, debug, is_enabled


@pytest.mark.parametrize("value", ["1", "true", "yes", "on", "anything"])
def test_is_enabled_for_truthy_values(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, value)

    assert is_enabled() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "  ", "FALSE"])
def test_is_disabled_for_falsy_values(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, value)

    assert is_enabled() is False


def test_is_disabled_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)

    assert is_enabled() is False


def test_debug_writes_to_stderr_when_enabled(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(ENV_VAR, "1")

    debug("무언가 잘못됨")

    captured = capsys.readouterr()
    assert "무언가 잘못됨" in captured.err
    assert captured.out == ""  # 커밋 메시지 출력과 섞이면 안 된다


def test_debug_stays_silent_when_disabled(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)

    debug("보이면 안 되는 메시지")

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == ""


def test_debug_never_raises_even_when_stderr_is_broken(monkeypatch: pytest.MonkeyPatch) -> None:
    """진단 출력이 새로운 실패 지점이 되어 커밋을 막아서는 안 된다 (F6)."""
    monkeypatch.setenv(ENV_VAR, "1")

    class BrokenStream:
        def write(self, _text: str) -> int:
            raise OSError("stream closed")

        def flush(self) -> None:
            raise OSError("stream closed")

    monkeypatch.setattr("sys.stderr", BrokenStream())

    debug("이 호출은 예외를 던지면 안 된다")
