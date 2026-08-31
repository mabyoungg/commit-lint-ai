# commit-lint-ai

[![CI](https://github.com/mabyoungg/commit-lint-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/mabyoungg/commit-lint-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

한국어 | **[English](README.en.md)**

Staged diff를 로컬 LLM(Ollama)으로 분석해, 부실한 커밋 메시지에 더 명확한 메시지를 제안하는 비침습적 Git `commit-msg` 훅 도구입니다.

```
$ git commit -m "fix"
commit-lint-ai: 커밋 메시지가 부실해 보입니다.
  변경 요약:
    modified: src/auth.py (+2/-0)
      @@ def login(user, password):
      +    if user.is_locked:
      +        raise AccountLocked(user.id)
  제안 메시지: fix: reject login when the account is locked
  [Enter] 제안 채택   [e] 직접 수정   [s] 원본 그대로 진행
>
```

- **로컬 우선**: 모든 분석은 로컬 Ollama 모델로 수행되며 diff/코드가 외부로 전송되지 않습니다. API 키도, 토큰 비용도, 텔레메트리도 없습니다.
- **비침습적**: 형식을 강제하지 않고 제안만 합니다. Enter/e/s로 채택·수정·무시를 직접 선택합니다.
- **Non-blocking**: Ollama 미설치, 응답 지연, 사용자 중단 등 어떤 상황에서도 커밋을 막지 않습니다(fail-open).
- **평소엔 느려지지 않음**: 값싼 휴리스틱으로 먼저 걸러, 이미 구체적인 메시지는 LLM을 아예 호출하지 않습니다.

## 왜 또 하나의 커밋 메시지 도구인가

**commitlint는 `fix: fix`를 통과시킵니다.** 형식 검사는 원리적으로 내용의 구체성을 판단할 수 없기 때문입니다.

**AI 커밋 메시지 생성기는 사람이 쓴 메시지를 버립니다.** 하지만 diff는 *무엇이* 바뀌었는지만 알려줄 뿐 *왜* 바뀌었는지는 모릅니다. "고객사에서 발견된 로그인 실패 대응" 같은 맥락은 diff 어디에도 없습니다. 게다가 대부분 코드를 클라우드 API로 전송합니다.

commit-lint-ai는 **원본 메시지를 프롬프트에 함께 넣어** 의도를 보존한 채 구체화하고, **로컬에서만** 동작하며, 최종 선택은 사용자에게 남깁니다. 자세한 비교는 [docs/comparison.md](docs/comparison.md)를 참고하세요.

## 요구사항

- Python 3.10+
- Git (Windows에서는 Git for Windows에 포함된 `sh`를 사용합니다)
- [Ollama](https://ollama.com)가 설치되어 실행 중이고, 사용할 모델이 pull되어 있어야 합니다.

```bash
ollama pull llama3.2
```

Windows / macOS / Linux에서 동작합니다.

## 설치

`commit-lint-ai` 명령이 PATH에 항상 존재해야 훅이 동작하므로, 격리된 환경에 설치하면서 명령을 PATH에 등록해 주는 `pipx` 사용을 권장합니다. (`uvx`처럼 매번 임시 환경에서 실행하는 방식은, 훅이 나중에 다시 실행될 때 그 환경이 남아 있지 않을 수 있어 적합하지 않습니다.)

PyPI 배포 후에는 아래 한 줄로 설치할 수 있습니다.

```bash
pipx install commit-lint-ai
```

아직 PyPI에 등록되지 않았으므로([로드맵](docs/roadmap.md) 참고), 현재는 저장소를 직접 설치해 사용합니다.

```bash
git clone https://github.com/mabyoungg/commit-lint-ai
cd commit-lint-ai
pipx install .
```

(pipx가 없다면 `pip install --user pipx` 후 사용하시면 됩니다.)

개발 중인 코드를 바로 반영하려면(수정할 때마다 재설치 없이) 아래처럼 로컬 venv에 편집 가능 설치를 사용합니다. 이 경우 `commit-lint-ai` 명령을 쓰려면 해당 venv를 activate해야 합니다.

```bash
python -m venv .venv
source .venv/bin/activate       # macOS / Linux
source .venv/Scripts/activate   # Windows Git Bash
pip install -e .
```

## 사용법

원하는 Git 저장소에서 훅을 설치합니다. 기본적으로 설치 직후 모델을 한 번 예열해 첫 커밋의 콜드스타트 지연을 줄입니다.

```bash
commit-lint-ai init            # 훅 설치 + 모델 예열
commit-lint-ai init --no-warm-up   # 예열 없이 훅만 설치
```

> 이미 다른 도구(husky, commitlint 등)의 `commit-msg` 훅이 있다면 `commit-msg.backup`으로 **자동 백업**한 뒤 설치합니다. 백업된 훅은 더 이상 실행되지 않으므로, 되돌리려면 백업 파일을 원래 이름으로 옮기세요.
>
> 훅은 저장소마다 설치해야 합니다. `.git/hooks/`는 clone으로 복제되지 않습니다.

이후 부실한 메시지로 커밋하면 훅이 자동으로 개입합니다. 그 외의 커밋에서는 아무 일도 일어나지 않습니다.

- 이미 충분히 설명적인 메시지는 LLM 호출 없이 그대로 통과합니다.
- `commit-lint-ai check <commit_msg_file>`은 훅이 내부적으로 호출하는 명령으로, 직접 실행할 일은 거의 없습니다.

설치 상태가 의심스러우면 진단 명령으로 한 번에 확인할 수 있습니다.

```bash
commit-lint-ai doctor
```

```
commit-lint-ai 진단

  [ok] 저장소        /path/to/repo
  [ok] 훅            .git/hooks/commit-msg
  [ok] 실행 파일     /usr/local/bin/commit-lint-ai
  [--] 설정          .commitlintai.yml 없음 (기본값 사용)
       enabled                True
       model                  llama3.2
       min_description_length 10
       timeout                10.0s
  [ok] Ollama        모델 1개 보유
  [ok] 모델          llama3.2

문제를 찾지 못했습니다.
```

훅을 제거하려면 아래 명령을 사용합니다. 다른 도구가 설치한 훅은 실수로 지우지 않도록 보호되며, 그래도 지우려면 `--force`를 붙입니다.

```bash
commit-lint-ai uninstall
```

## 동작 방식

커밋 메시지는 아래 순서로 처리되며, **어느 단계에서 실패하든 원본 메시지 그대로 커밋이 진행됩니다.**

1. **설정 확인** — `.commitlintai.yml`의 `enabled: false`면 아무 것도 하지 않습니다.
2. **휴리스틱 판정** — 아래 중 하나라도 해당하면 부실한 메시지로 보고 다음 단계로 넘어갑니다. 그렇지 않으면 LLM을 호출하지 않고 통과시킵니다.
   - 메시지가 비어 있음
   - `fix`, `update`, `wip`, `temp`, `misc`, `cleanup` 등 관용적으로 쓰이는 모호한 단어 하나로만 되어 있음
   - 설명 부분의 길이가 `min_description_length` 미만 (Conventional Commits 접두사 `feat:`, `fix(scope):` 등은 길이 계산에서 제외됩니다)
3. **입력 가능 여부 확인** — stdin이 터미널이 아니면(CI, 일부 GUI Git 클라이언트 등 물어볼 사람이 없는 환경) 제안 없이 조용히 통과시킵니다.
4. **LLM 제안** — staged diff 요약(파일별 상태·증감 수치와 **실제로 바뀐 줄의 발췌**)과 원본 메시지를 로컬 Ollama 모델에 보내 제안을 받습니다. 발췌에는 4,000자 상한이 있어 파일이 수십 개인 커밋에서도 프롬프트가 커지지 않습니다. Ollama가 없거나 `timeout`(기본 **10초**) 안에 응답하지 않으면 제안을 건너뜁니다.
5. **선택** — 프롬프트에서 Enter/e/s를 입력합니다. **30초** 동안 입력이 없으면 원본 메시지로 진행합니다.

여기에 더해 프로세스 전체에 **90초** 워치독이 걸려 있어, 예상치 못한 이유로 멈추더라도 원본 메시지를 그대로 둔 채 종료 코드 0으로 끝납니다. 즉 이 도구 때문에 커밋이 막히는 경우는 없습니다.

설계 배경과 7겹의 fail-open 안전장치는 [docs/architecture.md](docs/architecture.md)에 정리되어 있습니다.

### 왜 아무 일도 안 일어났는지 알고 싶을 때

fail-open은 안전하지만 실패가 조용합니다. 환경변수를 켜면 어느 단계에서 왜 넘어갔는지 stderr로 알려줍니다. 커밋을 막지 않는 동작은 그대로입니다.

```bash
COMMIT_LINT_AI_DEBUG=1 git commit -m "fix"
```

```
commit-lint-ai[debug]: LLM 호출 실패 (model=llama3.2, timeout=10.0s): ConnectError: ...
```

## 성능

llama3.2(3.2B, Q4_K_M) / Windows 11 기준 실측값입니다.

| 상황 | 추가 지연 | 빈도 |
|---|---|---|
| 구체적인 메시지 (휴리스틱 통과) | 프로세스 기동 시간뿐 | **대부분** |
| 부실한 메시지 + 모델 상주 | 약 0.45 s | 가끔 |
| 부실한 메시지 + 콜드스타트 | 약 3.7 s | 드묾 (`init`의 예열로 완화) |
| Ollama 미실행 / 모델 없음 | 즉시 폴백 | — |

이 저장소 자신의 커밋 22개를 휴리스틱 필터에 넣어본 결과 **0개 판정 / 22개 통과**였습니다. 측정 방법과 재현 코드는 [docs/benchmarks.md](docs/benchmarks.md)에 있습니다.

## 설정 (`.commitlintai.yml`)

저장소 루트에 아래 파일을 두면 동작을 조정할 수 있습니다. 파일은 `init`이 만들어 주지 않으므로 필요할 때 직접 생성하며, 파일이 없거나 값이 잘못되면 기본값을 사용합니다.

```yaml
enabled: true                 # false면 훅이 아무 것도 하지 않고 그대로 통과
model: llama3.2               # 사용할 Ollama 모델
min_description_length: 10    # 설명 부분이 이 길이 미만이면 부실한 메시지로 판단
timeout: 10                   # LLM 응답을 기다리는 최대 시간(초)
language: en                  # 제안 메시지의 언어 (en, ko)
scopes: [auth, api, db]       # 팀이 쓰는 scope 목록 (모델이 지어내지 않게 함)
```

`language: ko`로 두면 설명 부분을 한국어로 제안합니다. `feat:`, `fix:` 같은 타입 접두사는 Conventional Commits 규격이므로 언어와 무관하게 영어로 유지됩니다.

> 한국어 제안의 품질은 **모델에 크게 좌우됩니다.** 기본 모델인 llama3.2(3B)는 한국어가 약해 어색하거나 부정확한 문장을 내놓을 수 있습니다. 한국어로 쓴다면 다국어에 강한 모델(예: `qwen2.5`, `gemma2`)을 함께 지정하는 것을 권합니다.

`scopes`를 지정하면 모델이 그 목록 안에서 scope를 고르고, 맞는 것이 없으면 아예 지어내지 않고 생략합니다(`fix(auth): ...`).

> 커밋 메시지 형식을 **반드시** 강제해야 한다면 이 도구가 아니라 commitlint 같은 검증 도구를 쓰세요. commit-lint-ai는 제안만 하고 차단하지 않습니다.

각 키의 상세한 동작과 잘못된 값의 처리 방식은 [docs/configuration.md](docs/configuration.md)에 정리되어 있습니다.

## 문서

| | |
|---|---|
| [아키텍처](docs/architecture.md) | 설계 원칙, 모듈 구성, fail-open 다층 방어 |
| [설정 레퍼런스](docs/configuration.md) | `.commitlintai.yml` 전체 키 설명 |
| [트러블슈팅](docs/troubleshooting.md) | "커밋해도 아무 것도 안 뜬다" 등 |
| [개발 가이드](docs/development.md) | 환경 설정, 테스트, 자주 하는 작업 |
| [다른 도구와의 비교](docs/comparison.md) | commitlint / commitizen / aicommits |
| [성능 실측](docs/benchmarks.md) | 측정값과 재현 방법 |
| [로드맵](docs/roadmap.md) | 다음 계획과 하지 않을 것 |

## 개발

```bash
pip install -e ".[dev]"
pytest
```

테스트는 Ollama 없이도 전부 통과합니다(LLM 호출은 가짜 객체로 대체). CI는 Ubuntu / macOS / Windows × Python 3.10~3.13의 12개 조합에서 동일한 테스트를 실행합니다.

## 기여

기여를 환영합니다. 절차는 [CONTRIBUTING.md](CONTRIBUTING.md)를, 시작하기 좋은 작업은 [로드맵](docs/roadmap.md#020--사용성)을 참고하세요. 버그 리포트도 훌륭한 기여입니다.

## 프라이버시

코드는 이 컴퓨터 밖으로 나가지 않습니다. 이 도구가 만드는 유일한 네트워크 연결은 로컬 Ollama 데몬입니다. 자세한 내용과 검증 방법은 [SECURITY.md](SECURITY.md)에 있습니다.

## 라이선스

[MIT](LICENSE)
