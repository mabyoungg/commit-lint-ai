from __future__ import annotations

from typing import Any

import pytest

from commit_lint_ai.llm_client import build_prompt, suggest_commit_message, warm_up_model


class FakeChatClient:
    """실제 Ollama 서버 없이 테스트하기 위한 mock 클라이언트."""

    def __init__(self, response: Any = None, *, error: Exception | None = None) -> None:
        self._response = response
        self._error = error
        self.calls: list[dict[str, Any]] = []

    def chat(self, *, model: str, messages: list[dict[str, str]]) -> Any:
        self.calls.append({"model": model, "messages": messages})
        if self._error is not None:
            raise self._error
        return self._response


def test_build_prompt_includes_diff_and_original_message() -> None:
    prompt = build_prompt("added: a.py (+3/-0)", "fix")

    assert "added: a.py (+3/-0)" in prompt
    assert "fix" in prompt


def test_suggest_commit_message_returns_suggestion_on_success() -> None:
    client = FakeChatClient(response={"message": {"content": "feat: add login validation"}})

    result = suggest_commit_message("added: login.py (+20/-0)", "fix", client=client)

    assert result == "feat: add login validation"
    assert client.calls[0]["model"] == "llama3.2"


def test_suggest_commit_message_passes_custom_model() -> None:
    client = FakeChatClient(response={"message": {"content": "feat: x"}})

    suggest_commit_message("diff", "fix", client=client, model="qwen2.5-coder")

    assert client.calls[0]["model"] == "qwen2.5-coder"


def test_suggest_commit_message_returns_none_on_client_exception() -> None:
    client = FakeChatClient(error=ConnectionError("ollama not running"))

    result = suggest_commit_message("diff", "fix", client=client)

    assert result is None


def test_suggest_commit_message_returns_none_on_malformed_response() -> None:
    client = FakeChatClient(response={"unexpected": "shape"})

    result = suggest_commit_message("diff", "fix", client=client)

    assert result is None


def test_suggest_commit_message_returns_none_on_empty_content() -> None:
    client = FakeChatClient(response={"message": {"content": "   "}})

    result = suggest_commit_message("diff", "fix", client=client)

    assert result is None


def test_suggest_commit_message_strips_whitespace() -> None:
    client = FakeChatClient(response={"message": {"content": "  feat: add x  \n"}})

    result = suggest_commit_message("diff", "fix", client=client)

    assert result == "feat: add x"


def test_warm_up_model_returns_true_on_success() -> None:
    client = FakeChatClient(response={"message": {"content": "pong"}})

    result = warm_up_model(client=client)

    assert result is True
    assert client.calls[0]["model"] == "llama3.2"


def test_warm_up_model_passes_custom_model() -> None:
    client = FakeChatClient(response={"message": {"content": "pong"}})

    warm_up_model(client=client, model="qwen2.5-coder")

    assert client.calls[0]["model"] == "qwen2.5-coder"


def test_warm_up_model_returns_false_on_client_exception() -> None:
    client = FakeChatClient(error=ConnectionError("ollama not running"))

    result = warm_up_model(client=client)

    assert result is False
