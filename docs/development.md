# 개발 가이드

## 환경 설정

Python 3.10 이상이 필요합니다.

```bash
git clone https://github.com/mabyoungg/commit-lint-ai
cd commit-lint-ai
python -m venv .venv
source .venv/bin/activate       # macOS / Linux
source .venv/Scripts/activate   # Windows Git Bash
pip install -e ".[dev]"
```

편집 가능 설치(`-e`)를 쓰면 코드를 고칠 때마다 재설치할 필요가 없습니다.

## 테스트

```bash
pytest              # 전체 (146개)
pytest -q           # 간결한 출력
pytest tests/test_hook.py -v
pytest -k rename    # 이름으로 필터
```

**테스트는 Ollama가 없어도 전부 통과합니다.** LLM 호출은 `FakeChatClient`로 대체되고, git이 필요한 테스트는 `tmp_path`에 임시 저장소를 만들어 실제 `git init`/`git commit`을 실행합니다. 따라서 git은 PATH에 있어야 합니다.

일부 테스트는 POSIX `sh`로 훅 스크립트를 직접 실행합니다. `sh`를 찾을 수 없는 플랫폼에서는 자동으로 skip 처리됩니다.

커버리지를 함께 보려면:

```bash
pytest --cov --cov-report=term-missing
```

CI는 80%를 하한선으로 강제합니다. 실제 터미널 서브프로세스를 띄우는 `prompt_io`는 단위 테스트로 덮기 어려워 전체 수치가 낮게 잡히므로, 회귀를 막을 만큼만 낮게 잡아둔 값입니다.

## 린트와 포매팅

[ruff](https://docs.astral.sh/ruff/)를 씁니다. CI에서 두 명령 모두 검사하므로, PR 전에 로컬에서 돌려보세요.

```bash
ruff check .          # 린트
ruff check . --fix    # 자동 수정 가능한 것만 수정
ruff format .         # 포매팅
ruff format --check . # 포매팅 검사 (CI와 동일)
```

`BLE001`(광범위한 `except`)은 **켜져 있습니다.** 이 도구의 fail-open 설계상 넓은 예외 처리가 필요한 지점이 있지만, 손에 꼽을 만큼만 있어야 하고 각각 사유를 적은 `noqa`로 명시되어야 하기 때문입니다.

```python
except Exception:  # noqa: BLE001 - 호출 실패는 전부 제안 없음으로 흡수한다 (F6)
```

## CI

CI는 세 개의 잡으로 구성됩니다([ci.yml](../.github/workflows/ci.yml)).

| 잡 | 하는 일 |
|---|---|
| `ruff` | 린트 + 포매팅 검사 |
| `pytest` | Ubuntu / macOS / Windows × Python 3.10~3.13의 **12개 조합** |
| `build` | sdist·wheel 빌드 후 `twine check`로 배포 메타데이터 검증 |

## 코드 구조

모듈 구성과 설계 의도는 [architecture.md](architecture.md)에 정리되어 있습니다. 핵심만 요약하면,

- 의존 방향이 한 방향(`cli → {hook, installer, diagnostics} → 나머지 → git`)이고 순환이 없습니다.
- `hook.decide_final_message()`는 diff 조회·LLM 호출·프롬프트·설정·tty 판정을 전부 **주입 가능한 키워드 인자**로 받습니다. 새 분기를 추가할 때도 실제 git이나 Ollama 없이 테스트할 수 있습니다.

```python
result = decide_final_message(
    "fix",
    config=Config(min_description_length=100),
    get_diff_summary=lambda **_: "modified: a.py (+1/-0)",
    get_suggestion=lambda *_a, **_kw: "fix: a longer suggested message",
    prompt=make_prompt(""),
    echo=lambda _msg: None,
    is_interactive=lambda: True,
)
```

## 자주 하는 작업

### 휴리스틱 규칙 추가하기

1. `src/commit_lint_ai/heuristic_filter.py`의 `needs_llm_suggestion()`에 조건을 추가합니다.
2. `VAGUE_DESCRIPTIONS`에 단어만 추가하는 경우라면 집합에 넣으면 끝입니다.
3. `tests/test_heuristic_filter.py`에 통과/미통과 양쪽 케이스를 모두 추가합니다.

새 규칙은 **거짓 양성(false positive)에 보수적**이어야 합니다. 멀쩡한 메시지에 프롬프트를 띄우는 것이, 부실한 메시지를 놓치는 것보다 훨씬 성가시기 때문입니다.

### 폴백 지점 추가하기

새로 `return original_message`로 빠지는 경로를 만들었다면 [`debug.py`](../src/commit_lint_ai/debug.py)의 `debug()`로 이유를 남겨주세요. fail-open은 조용해서 안전하지만, 조용한 만큼 사용자가 원인을 알 수 없습니다.

```python
from .debug import debug

debug("staged 변경을 읽을 수 없어 제안을 건너뜀: ...")
```

`COMMIT_LINT_AI_DEBUG=1`일 때만 stderr로 나가며, 출력이 실패해도 예외를 던지지 않습니다.

### 새 언어 추가하기

`llm_client.py`의 `_LANGUAGE_PROMPTS`에 항목을 하나 더하면 끝입니다.

```python
_LANGUAGE_PROMPTS = {
    "en": "",
    "ko": (...),
    "ja": "Write the description in Japanese. Keep the Conventional Commits type ...",
}
```

지시문에 반드시 넣어야 할 것이 두 가지 있습니다.

1. **타입과 scope는 영어로 유지하라** — Conventional Commits 규격이 영어 타입을 규정하고, 휴리스틱 필터가 그 접두사를 인식해 설명 길이를 잽니다. 접두사가 번역되면 판정이 어긋납니다.
2. **다른 문자 체계를 섞지 말라** — 작은 모델은 비영어 출력에서 문자를 섞습니다. 한국어 실측에서 llama3.2(3B)가 한자와 키릴 문자를 섞어 내놓아, 지시문에 명시적으로 금지해 해결했습니다.

테스트는 `tests/test_llm_client.py`의 언어 절을 따라 쓰면 됩니다. 지시문이 프롬프트에 들어가는지, 모르는 값이 영어로 폴백하는지 두 가지를 확인합니다. **실제 모델로도 몇 번 돌려보세요** — 단위 테스트는 지시문의 존재만 확인할 뿐 출력 품질은 검증하지 못합니다.

### 설정 키 추가하기

1. `config.py`의 `Config` 데이터클래스에 필드와 기본값 추가
2. `load_config()`의 파싱에 `raw.get(...)` 한 줄 추가 — 타입 변환을 `try` 블록 안에 두어야 잘못된 값이 기본값으로 폴백합니다
3. `tests/test_config.py`에 정상 파싱 케이스와 잘못된 값 폴백 케이스 추가
4. [configuration.md](configuration.md)와 README에 문서화

### 프롬프트 수정하기

`llm_client.py`의 `_SYSTEM_PROMPT`와 `build_prompt()`입니다. 모델이 설명문을 덧붙이지 않고 제목 줄 하나만 반환하도록 지시하는 부분이 중요합니다. 바꾼 뒤에는 실제 저장소에서 여러 유형의 diff로 직접 확인해 보세요 — 단위 테스트로는 출력 품질을 검증할 수 없습니다.

## 실환경 확인

단위 테스트로 잡히지 않는 문제(터미널별 입력 처리, 콜드스타트 지연, PATH 변화)가 있으므로, 동작을 바꾼 뒤에는 실제 저장소에서 한 번 돌려보는 것을 권합니다.

```bash
mkdir /tmp/demo && cd /tmp/demo && git init
commit-lint-ai init
echo "print('hi')" > a.py && git add a.py
git commit -m "fix"
```

```bash
commit-lint-ai doctor                       # 설치 상태 진단
COMMIT_LINT_AI_DEBUG=1 git commit -m "fix"  # 폴백 이유 확인
```

확인할 것:

- 제안 프롬프트가 뜨는가
- Enter / e / s 세 경로가 모두 의도대로 동작하는가
- Ollama를 끈 상태에서도 커밋이 정상적으로 되는가 (fail-open)
- `git log -1 --format=%s`로 최종 메시지가 기대와 같은가

## 커밋 메시지 규칙

[Conventional Commits](https://www.conventionalcommits.org/)를 따릅니다.

```
feat: add model warm-up option to init command
fix: parse staged changes with -z
docs: document the timeout setting
refactor: extract shared git command plumbing into git module
test: add coverage for rename detection
```

한 커밋은 **독립적으로 빌드·테스트가 통과하는 상태**여야 합니다. 리팩터링을 여러 커밋으로 나눌 때는 순서에 주의하세요 — 뒤 커밋에서 추가되는 함수를 앞 커밋이 import하면 그 시점의 트리가 깨집니다.

## PR 보내기

절차는 [CONTRIBUTING.md](../CONTRIBUTING.md)에 있습니다.
