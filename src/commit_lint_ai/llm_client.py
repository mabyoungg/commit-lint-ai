from __future__ import annotations

from typing import Any, Protocol

DEFAULT_MODEL = "llama3.2"
DEFAULT_TIMEOUT = 3.0
WARM_UP_TIMEOUT = 60.0

_SYSTEM_PROMPT = (
    "You are a git commit message assistant. Given a summary of staged changes "
    "and the author's original commit message, suggest a single, clearer commit "
    "message in the Conventional Commits format (e.g. 'feat: ...', 'fix: ...'). "
    "Respond with only the commit message subject line, no explanation."
)


class ChatClient(Protocol):
    def chat(self, *, model: str, messages: list[dict[str, str]]) -> Any: ...


def build_prompt(diff_summary: str, original_message: str) -> str:
    return (
        f"Original commit message: {original_message}\n\n"
        f"Staged changes:\n{diff_summary}\n\n"
        "Suggest a clearer Conventional Commits message."
    )


def suggest_commit_message(
    diff_summary: str,
    original_message: str,
    *,
    client: ChatClient | None = None,
    model: str = DEFAULT_MODEL,
    timeout: float = DEFAULT_TIMEOUT,
) -> str | None:
    """LLM에 커밋 메시지 개선을 요청한다.

    호출 실패, 타임아웃, 응답 파싱 실패 등 어떤 이유로든 제안을 만들 수 없으면
    예외를 던지지 않고 None을 반환한다 (fail-open, F6).
    """
    if client is None:
        client = _default_client(timeout=timeout)

    try:
        response = client.chat(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": build_prompt(diff_summary, original_message)},
            ],
        )
    except Exception:
        return None

    try:
        content = response["message"]["content"]
    except (KeyError, TypeError, IndexError):
        return None

    suggestion = content.strip() if isinstance(content, str) else ""
    return suggestion or None


def warm_up_model(
    *,
    client: ChatClient | None = None,
    model: str = DEFAULT_MODEL,
    timeout: float = WARM_UP_TIMEOUT,
) -> bool:
    """모델을 미리 메모리에 로드해 첫 커밋 시점의 콜드스타트 지연을 줄인다.

    `commit-lint-ai init` 시점처럼 커밋 경로 밖에서 한 번 호출하는 용도이므로
    `suggest_commit_message`보다 훨씬 긴 기본 타임아웃을 쓴다. 실패해도 예외를
    던지지 않고 False만 반환한다 (F6과 동일한 fail-open 원칙).
    """
    if client is None:
        client = _default_client(timeout=timeout)

    try:
        client.chat(model=model, messages=[{"role": "user", "content": "ping"}])
        return True
    except Exception:
        return False


def _default_client(*, timeout: float) -> ChatClient:
    import ollama

    return ollama.Client(timeout=timeout)
