"""`.commitlintai.yml` 파싱과 기본값.

설정 오류가 커밋을 막아서는 안 되므로, 파일이 없거나 값이 잘못되면 경고 없이
기본값으로 물러난다 (F6).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .debug import debug
from .heuristic_filter import MIN_DESCRIPTION_LENGTH
from .llm_client import DEFAULT_LANGUAGE, DEFAULT_MODEL, DEFAULT_TIMEOUT

CONFIG_FILENAME = ".commitlintai.yml"


@dataclass(frozen=True)
class Config:
    enabled: bool = True
    model: str = DEFAULT_MODEL
    min_description_length: int = MIN_DESCRIPTION_LENGTH
    timeout: float = DEFAULT_TIMEOUT
    language: str = DEFAULT_LANGUAGE
    # 팀 컨벤션. 튜플로 두는 것은 Config가 frozen이기 때문이다 (리스트는 해시되지 않는다).
    scopes: tuple[str, ...] = ()


def _parse_scopes(value: object) -> tuple[str, ...]:
    """scopes 값을 문자열 튜플로 읽는다.

    문자열 하나를 그대로 넘기면 list()가 글자 단위로 쪼개 'a', 'u', 't', 'h'가 되어
    조용히 엉뚱한 결과가 나온다. 그래서 리스트인지 명시적으로 확인하고, 아니면
    ValueError로 알려 전체 설정이 기본값으로 물러나게 한다.
    """
    if isinstance(value, tuple):
        value = list(value)
    if not isinstance(value, list):
        raise ValueError(f"scopes는 목록이어야 합니다: {value!r}")
    return tuple(str(item) for item in value)


def load_config(cwd: str | None = None) -> Config:
    """저장소 루트의 .commitlintai.yml을 읽어 설정을 반환한다 (F7).

    파일이 없거나 파싱에 실패하거나 형식이 잘못됐으면 기본값으로 폴백한다.
    설정 오류가 커밋을 막아서는 안 되기 때문이다 (F6과 동일한 fail-open 원칙).
    """
    path = Path(cwd or ".") / CONFIG_FILENAME
    if not path.exists():
        return Config()

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        debug(f"{path} 문법 오류로 기본 설정을 사용함: {exc}")
        return Config()

    if not isinstance(raw, dict):
        debug(f"{path}의 최상위가 매핑이 아니라 기본 설정을 사용함")
        return Config()

    defaults = Config()
    try:
        return Config(
            enabled=bool(raw.get("enabled", defaults.enabled)),
            model=str(raw.get("model", defaults.model)),
            min_description_length=int(
                raw.get("min_description_length", defaults.min_description_length)
            ),
            timeout=float(raw.get("timeout", defaults.timeout)),
            language=str(raw.get("language", defaults.language)),
            scopes=_parse_scopes(raw.get("scopes", defaults.scopes)),
        )
    except (TypeError, ValueError) as exc:
        debug(f"{path}의 값 형식이 잘못되어 기본 설정을 사용함: {exc}")
        return defaults
