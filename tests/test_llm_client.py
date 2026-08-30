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


# --- 응답 정리 --------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("`fix: add retry`", "fix: add retry"),
        ('"fix: add retry"', "fix: add retry"),
        ("'fix: add retry'", "fix: add retry"),
        ('`"fix: add retry"`', "fix: add retry"),
        ("  fix: add retry  ", "fix: add retry"),
        ("fix: add retry\n\nThis change adds a retry helper.", "fix: add retry"),
    ],
)
def test_suggest_commit_message_strips_decoration_from_response(raw: str, expected: str) -> None:
    """제목만 달라고 해도 모델은 종종 감싸거나 설명을 덧붙인다."""
    client = FakeChatClient(response={"message": {"content": raw}})

    assert suggest_commit_message("modified: a.py (+1/-0)", "fix", client=client) == expected


def test_suggest_commit_message_keeps_backticks_inside_the_subject() -> None:
    """감싼 장식만 벗겨야 한다. 문장 안의 백틱은 작성자가 의도한 것이다."""
    client = FakeChatClient(response={"message": {"content": "fix: honour `CACHE_TTL` on lookup"}})

    result = suggest_commit_message("modified: a.py (+1/-0)", "fix", client=client)

    assert result == "fix: honour `CACHE_TTL` on lookup"
