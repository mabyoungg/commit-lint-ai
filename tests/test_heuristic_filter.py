from __future__ import annotations

import pytest

from commit_lint_ai.heuristic_filter import needs_llm_suggestion


@pytest.mark.parametrize(
    "message",
    [
        "fix",
        "FIX",
        "update",
        "wip",
        "fix: fix",
        "fix bug",
        "asdf",
        "",
        "   ",
        "docs: nit",
    ],
)
def test_poor_messages_need_llm_suggestion(message: str) -> None:
    assert needs_llm_suggestion(message) is True


@pytest.mark.parametrize(
    "message",
    [
        "fix: login button not responding on mobile safari",
        "docs: update README with installation instructions",
        "adjusted the login flow to handle expired tokens correctly",
        "feat(auth): add refresh token rotation for expired sessions",
    ],
)
def test_descriptive_messages_do_not_need_llm_suggestion(message: str) -> None:
    assert needs_llm_suggestion(message) is False


def test_multiline_message_only_checks_subject_line() -> None:
    message = "fix: handle expired session tokens on refresh\n\nSee #123 for details."
    assert needs_llm_suggestion(message) is False


def test_custom_min_description_length() -> None:
    assert needs_llm_suggestion("fix: short", min_description_length=3) is False
    assert needs_llm_suggestion("fix: short", min_description_length=100) is True
