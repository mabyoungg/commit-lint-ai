from __future__ import annotations

import re

MIN_DESCRIPTION_LENGTH = 10

VAGUE_DESCRIPTIONS = {
    "fix", "fixes", "fixed", "fixing",
    "update", "updates", "updated", "updating",
    "wip", "temp", "tmp",
    "misc", "minor", "change", "changes",
    "stuff", "test", "cleanup", "refactor",
    "commit", "asdf", "wtf",
}

_CONVENTIONAL_PREFIX_RE = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([^)]*\))?!?:\s*(?P<description>.*)$",
    re.IGNORECASE,
)


def first_line(message: str) -> str:
    """커밋 메시지에서 제목 줄(첫 줄)만 뽑아낸다. 비어 있으면 빈 문자열."""
    stripped = message.strip()
    return stripped.splitlines()[0] if stripped else ""


def _extract_description(subject: str) -> str:
    match = _CONVENTIONAL_PREFIX_RE.match(subject)
    return match.group("description").strip() if match else subject


def needs_llm_suggestion(message: str, *, min_description_length: int = MIN_DESCRIPTION_LENGTH) -> bool:
    """커밋 메시지가 명백히 부실해 LLM 제안 대상인지 휴리스틱으로 판단한다."""
    subject = first_line(message)
    if not subject:
        return True

    description = _extract_description(subject)
    normalized = description.strip().lower().rstrip(".!")

    if not normalized:
        return True
    if normalized in VAGUE_DESCRIPTIONS:
        return True
    if len(description) < min_description_length:
        return True
    return False
