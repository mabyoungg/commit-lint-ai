"""LLM을 부르기 전에 커밋 메시지 품질을 값싸게 1차 판정한다.

대부분의 커밋 메시지는 이미 충분히 구체적이다. 여기서 걸러내면 LLM 호출과 그에
따른 지연이 아예 발생하지 않아, 평소 커밋 속도가 느려지지 않는다.
"""

from __future__ import annotations

import re

# 이 길이 미만이면 부실한 메시지로 본다. Conventional Commits 접두사를 뺀 설명 부분만 잰다.
# 멀쩡한 메시지에 프롬프트를 띄우는 쪽이 부실한 메시지를 놓치는 쪽보다 훨씬 성가시므로
# 보수적으로 잡은 값이며, .commitlintai.yml의 min_description_length로 바꿀 수 있다.
MIN_DESCRIPTION_LENGTH = 10

# fmt: off
VAGUE_DESCRIPTIONS = {
    "fix", "fixes", "fixed", "fixing",
    "update", "updates", "updated", "updating",
    "wip", "temp", "tmp",
    "misc", "minor", "change", "changes",
    "stuff", "test", "cleanup", "refactor",
    "commit", "asdf", "wtf",
}
# fmt: on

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


def needs_llm_suggestion(
    message: str, *, min_description_length: int = MIN_DESCRIPTION_LENGTH
) -> bool:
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
    return len(description) < min_description_length
