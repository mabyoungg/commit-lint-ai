"""폴백이 일어난 이유를 알려주는 선택적 진단 출력.

이 도구는 어떤 실패도 커밋을 막지 않는다(fail-open, F6). 안전하지만, 뒤집어 말하면
문제가 생겨도 조용히 넘어가기 때문에 사용자가 "가끔 제안이 안 뜬다"는 증상만 보고
원인을 알 방법이 없다. 환경변수를 켜면 그 이유를 stderr로 흘려보낸다.

출력 자체가 새로운 실패 지점이 되어서는 안 되므로, 어떤 오류가 나도 삼킨다.
"""

from __future__ import annotations

import contextlib
import os
import sys

ENV_VAR = "COMMIT_LINT_AI_DEBUG"

_DISABLED_VALUES = {"", "0", "false", "no", "off"}


def is_enabled() -> bool:
    """진단 출력이 켜져 있는지 확인한다."""
    return os.environ.get(ENV_VAR, "").strip().lower() not in _DISABLED_VALUES


def debug(message: str) -> None:
    """진단 메시지를 stderr에 남긴다. 꺼져 있으면 아무 일도 하지 않는다."""
    if not is_enabled():
        return
    # 진단 출력이 새로운 실패 지점이 되어서는 안 된다 (F6).
    with contextlib.suppress(Exception):
        print(f"commit-lint-ai[debug]: {message}", file=sys.stderr, flush=True)
