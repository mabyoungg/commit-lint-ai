"""로컬 Ollama 호출과 프롬프트 구성.

이 모듈이 이 도구가 만드는 유일한 네트워크 경로이며, 상대는 로컬 Ollama 데몬뿐이다.
호출이 어떤 이유로 실패하든 예외를 밖으로 내보내지 않고 None이나 False로 돌려준다 (F6).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from .debug import debug

DEFAULT_MODEL = "llama3.2"
DEFAULT_LANGUAGE = "en"

# 모델이 메모리에 올라와 있으면 응답은 1초 안쪽이지만, 언로드된 뒤 첫 호출은 모델을
# 로드하는 시간이 더해진다(llama3.2 3B 기준 측정값 약 3.7초). 이 값이 너무 짧으면 한동안
# 커밋을 하지 않아 모델이 내려간 뒤의 첫 커밋마다 제안이 조용히 사라진다. 반대로 너무
# 길면 실패한 경우 커밋 흐름을 그만큼 붙잡는다. 더 크고 느린 모델을 쓰는 경우는
# .commitlintai.yml의 timeout으로 늘릴 수 있다.
DEFAULT_TIMEOUT = 10.0
WARM_UP_TIMEOUT = 60.0

# 모델 목록 조회는 추론이 없으므로 짧아도 충분하다 (doctor 진단용).
LIST_TIMEOUT = 5.0

# scope를 잔뜩 적어두면 매 커밋마다 프롬프트가 그만큼 커지고, 정작 중요한 diff
# 발췌가 모델의 주의에서 밀려난다.
MAX_SCOPES = 30

_BASE_PROMPT = """You are a git commit message assistant. Given a summary of staged
changes and the author's original commit message, suggest a single, clearer commit
message in the Conventional Commits format (e.g. 'feat: ...', 'fix: ...').

The summary lists one file per entry, followed by an excerpt of the change: lines
starting with '+' were added, lines starting with '-' were removed, and a line
starting with '@@' names the function the change sits in. Base your message on what
those lines actually do, not on the file names alone.

The author's original message carries intent that the diff cannot show, so keep it
when it is meaningful and make it more specific rather than replacing it.

Respond with only the commit message subject line, no explanation."""


# 언어별 추가 지시. 접두사(feat, fix 등)는 어떤 언어에서도 영어 그대로 둬야 한다.
# 휴리스틱 필터가 그 접두사를 인식해 설명 길이를 재고, Conventional Commits 자체가
# 영어 타입을 규정하기 때문이다.
_LANGUAGE_PROMPTS = {
    "en": "",
    "ko": (
        "Write the description in Korean, using only Hangul, spaces, and ASCII "
        "identifiers taken from the code. Never use Chinese characters, Japanese kana, "
        "or Cyrillic letters. Keep the Conventional Commits type and scope in English. "
        "Use a concise noun-ending style, not a polite sentence ending. "
        "Example: 'fix: 잠긴 계정의 로그인 거부'"
    ),
}


def _language_instruction(language: str) -> str:
    instruction = _LANGUAGE_PROMPTS.get(language.strip().lower())
    if instruction is None:
        debug(f"모르는 language 값이라 영어로 제안한다: {language!r}")
        return _LANGUAGE_PROMPTS[DEFAULT_LANGUAGE]
    return instruction


def _scope_instruction(scopes: Sequence[str]) -> str:
    """팀이 쓰는 scope 목록을 알려준다. 모델이 scope를 지어내는 것을 막는 것이 목적이다."""
    usable = [s.strip() for s in scopes if s.strip()][:MAX_SCOPES]
    if not usable:
        return ""
    if len(scopes) > MAX_SCOPES:
        debug(f"scope가 {len(scopes)}개라 앞 {MAX_SCOPES}개만 프롬프트에 넣는다")
    listed = ", ".join(usable)
    return (
        f"This project uses these commit scopes: {listed}. "
        "Use the one that fits the change, like 'fix(auth): ...'. "
        "If none of them fits, leave the scope out entirely rather than inventing one."
    )


def build_system_prompt(language: str = DEFAULT_LANGUAGE, *, scopes: Sequence[str] = ()) -> str:
    """언어 설정과 팀의 scope 목록을 반영한 시스템 프롬프트를 만든다.

    모르는 언어 값이나 빈 설정은 조용히 무시하고 기본 프롬프트로 물러난다. 설정
    오타 때문에 제안이 통째로 사라져서는 안 되기 때문이다 (F6과 같은 fail-open 원칙).
    """
    parts = [
        _BASE_PROMPT,
        _language_instruction(language),
        _scope_instruction(scopes),
    ]
    return "\n\n".join(part for part in parts if part).strip()


class ChatClient(Protocol):
    def chat(self, *, model: str, messages: list[dict[str, str]]) -> Any: ...


_WRAPPING_QUOTES = ("`", '"', "'")


def _clean_suggestion(content: str) -> str:
    """모델 응답에서 커밋 제목 한 줄만 뽑아낸다.

    설명 없이 제목만 달라고 지시해도 모델은 종종 백틱이나 따옴표로 감싸거나 여러 줄로
    답한다. 그대로 두면 그 장식이 커밋 메시지에 그대로 박힌다. 두 겹으로 감싸는 경우도
    있어 한 번만 벗기면 부족하다.
    """
    stripped = content.strip()
    if not stripped:
        return ""

    line = stripped.splitlines()[0].strip()
    for _ in range(2):
        for quote in _WRAPPING_QUOTES:
            if len(line) > 1 and line.startswith(quote) and line.endswith(quote):
                line = line[1:-1].strip()
                break
        else:
            break
    return line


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
    language: str = DEFAULT_LANGUAGE,
    scopes: Sequence[str] = (),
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
                {
                    "role": "system",
                    "content": build_system_prompt(language, scopes=scopes),
                },
                {"role": "user", "content": build_prompt(diff_summary, original_message)},
            ],
        )
    except Exception as exc:  # noqa: BLE001 - 호출 실패는 전부 제안 없음으로 흡수한다 (F6)
        debug(
            f"LLM 호출 실패 (model={model}, timeout={timeout}s): "
            f"{type(exc).__name__}: {exc}. Ollama가 실행 중인지, 모델이 pull되어 있는지 "
            f"확인하세요. 응답이 느린 것이 원인이라면 .commitlintai.yml의 timeout을 늘리세요."
        )
        return None

    try:
        content = response["message"]["content"]
    except (KeyError, TypeError, IndexError):
        debug(f"LLM 응답 형식을 해석할 수 없음: {response!r}")
        return None

    suggestion = _clean_suggestion(content) if isinstance(content, str) else ""
    if not suggestion:
        debug("LLM이 빈 제안을 반환함")
        return None
    return suggestion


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
    except Exception as exc:  # noqa: BLE001 - 예열 실패는 알리기만 하고 넘어간다 (F6)
        debug(f"모델 예열 실패 (model={model}): {type(exc).__name__}: {exc}")
        return False


def list_models(*, timeout: float = LIST_TIMEOUT) -> list[str] | None:
    """로컬 Ollama가 가지고 있는 모델 이름 목록을 반환한다.

    `doctor` 명령의 진단용이다. Ollama에 접근할 수 없으면 빈 목록이 아니라 None을
    반환해, "모델이 하나도 없음"과 "Ollama가 응답하지 않음"을 구분한다.
    """
    try:
        import ollama

        response = ollama.Client(timeout=timeout).list()
        models = response["models"]
        return [m["model"] for m in models]
    except Exception as exc:  # noqa: BLE001 - 진단 명령이므로 원인만 남기고 넘어간다
        debug(f"모델 목록 조회 실패: {type(exc).__name__}: {exc}")
        return None


def _default_client(*, timeout: float) -> ChatClient:
    import ollama

    return ollama.Client(timeout=timeout)
