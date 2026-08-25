# commit-lint-ai

Staged diff를 로컬 LLM(Ollama)으로 분석해, 부실한 커밋 메시지에 더 명확한 메시지를 제안하는 비침습적 Git `commit-msg` 훅 도구입니다.

- **로컬 우선**: 모든 분석은 로컬 Ollama 모델로 수행되며 diff/코드가 외부로 전송되지 않습니다.
- **비침습적**: 형식을 강제하지 않고 제안만 합니다. Enter/e/s로 채택·수정·무시를 직접 선택합니다.
- **Non-blocking**: Ollama 미설치, 응답 지연, 사용자 중단 등 어떤 상황에서도 커밋을 막지 않습니다(fail-open).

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

아직 PyPI에 등록되지 않았으므로, 현재는 저장소를 직접 설치해 사용합니다.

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

> `init`은 `.git/hooks/commit-msg`를 **덮어씁니다.** 이미 사용 중인 `commit-msg` 훅이 있다면 먼저 백업하세요.

이후 부실한 메시지로 커밋하면 훅이 자동으로 개입합니다.

```
$ git commit -m "fix"
commit-lint-ai: 커밋 메시지가 부실해 보입니다.
  변경 요약:
    modified: src/auth.py (+2/-0)
  제안 메시지: fix: reject login when account is locked
  [Enter] 제안 채택   [e] 직접 수정   [s] 원본 그대로 진행
>
```

- 이미 충분히 설명적인 메시지는 LLM 호출 없이 그대로 통과합니다.
- `commit-lint-ai check <commit_msg_file>`은 훅이 내부적으로 호출하는 명령으로, 직접 실행할 일은 거의 없습니다.

훅을 제거하려면 설치된 파일을 지우면 됩니다(별도 uninstall 명령은 없습니다).

```bash
rm .git/hooks/commit-msg
```

## 동작 방식

커밋 메시지는 아래 순서로 처리되며, **어느 단계에서 실패하든 원본 메시지 그대로 커밋이 진행됩니다.**

1. **설정 확인** — `.commitlintai.yml`의 `enabled: false`면 아무 것도 하지 않습니다.
2. **휴리스틱 판정** — 아래 중 하나라도 해당하면 부실한 메시지로 보고 다음 단계로 넘어갑니다. 그렇지 않으면 LLM을 호출하지 않고 통과시킵니다.
   - 메시지가 비어 있음
   - `fix`, `update`, `wip`, `temp`, `misc`, `cleanup` 등 관용적으로 쓰이는 모호한 단어 하나로만 되어 있음
   - 설명 부분의 길이가 `min_description_length` 미만 (Conventional Commits 접두사 `feat:`, `fix(scope):` 등은 길이 계산에서 제외됩니다)
3. **입력 가능 여부 확인** — stdin이 터미널이 아니면(CI, 일부 GUI Git 클라이언트 등 물어볼 사람이 없는 환경) 제안 없이 조용히 통과시킵니다.
4. **LLM 제안** — staged diff 요약과 원본 메시지를 로컬 Ollama 모델에 보내 제안을 받습니다. Ollama가 없거나 `timeout`(기본 **10초**) 안에 응답하지 않으면 제안을 건너뜁니다.
5. **선택** — 프롬프트에서 Enter/e/s를 입력합니다. **30초** 동안 입력이 없으면 원본 메시지로 진행합니다.

여기에 더해 프로세스 전체에 **90초** 워치독이 걸려 있어, 예상치 못한 이유로 멈추더라도 원본 메시지를 그대로 둔 채 종료 코드 0으로 끝납니다. 즉 이 도구 때문에 커밋이 막히는 경우는 없습니다.

> 모델이 메모리에 올라와 있으면 응답은 1초 안쪽이지만, 언로드된 뒤 첫 호출에는 모델 로딩 시간이 더해집니다(llama3.2 3B 기준 약 3.7초). 기본 10초는 이를 감안한 값이며, 더 크고 느린 모델을 쓴다면 `timeout`을 늘리세요. 타임아웃을 넘기면 제안 없이 원본 메시지로 그냥 통과합니다. `commit-lint-ai init`의 예열은 첫 커밋에서 이 지연을 없애기 위한 것입니다.

## 설정 (`.commitlintai.yml`)

저장소 루트에 아래 파일을 두면 동작을 조정할 수 있습니다. 파일은 `init`이 만들어 주지 않으므로 필요할 때 직접 생성하며, 파일이 없거나 값이 잘못되면 기본값을 사용합니다.

```yaml
enabled: true                 # false면 훅이 아무 것도 하지 않고 그대로 통과
model: llama3.2               # 사용할 Ollama 모델
min_description_length: 10    # 설명 부분이 이 길이 미만이면 부실한 메시지로 판단
timeout: 10                   # LLM 응답을 기다리는 최대 시간(초)
```

## 개발

```bash
pip install -e ".[dev]"
pytest
```

## 라이선스

[MIT](LICENSE)
