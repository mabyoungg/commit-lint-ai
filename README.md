# commit-lint-ai

Staged diff를 로컬 LLM(Ollama)으로 분석해, 부실한 커밋 메시지에 더 명확한 메시지를 제안하는 비침습적 Git `commit-msg` 훅 도구입니다.

- **로컬 우선**: 모든 분석은 로컬 Ollama 모델로 수행되며 diff/코드가 외부로 전송되지 않습니다.
- **비침습적**: 형식을 강제하지 않고 제안만 합니다. Enter/e/s로 채택·수정·무시를 직접 선택합니다.
- **Non-blocking**: Ollama 미설치, 응답 지연, 사용자 중단 등 어떤 상황에서도 커밋을 막지 않습니다(fail-open).

## 요구사항

- Python 3.10+
- [Ollama](https://ollama.com)가 설치되어 실행 중이고, 사용할 모델이 pull되어 있어야 합니다.

```bash
ollama pull llama3.2
```

## 설치

PyPI 배포 후에는 아래처럼 한 번에 설치할 수 있습니다.

```bash
uvx commit-lint-ai init
```

아직 PyPI에 등록되지 않았으므로, 현재는 `pipx`로 저장소를 직접 설치해 사용합니다. `pip install .`과 달리 격리된 환경에 설치되면서 `commit-lint-ai` 명령이 별도 활성화 없이 바로 PATH에 잡히므로 이 방법을 권장합니다.

```bash
git clone https://github.com/mabyoungg/commit-lint-ai
cd commit-lint-ai
pipx install .
```

(pipx가 없다면 `pip install --user pipx` 후 사용하시면 됩니다.)

개발 중인 코드를 바로 반영하려면(수정할 때마다 재설치 없이) 아래처럼 로컬 venv에 편집 가능 설치를 사용합니다. 이 경우 `commit-lint-ai` 명령을 쓰려면 해당 venv를 activate해야 합니다.

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash 기준
pip install -e .
```

## 사용법

원하는 Git 저장소에서 훅을 설치합니다. 기본적으로 설치 직후 모델을 한 번 예열해 첫 커밋의 콜드스타트 지연을 줄입니다.

```bash
commit-lint-ai init            # 훅 설치 + 모델 예열
commit-lint-ai init --no-warm-up   # 예열 없이 훅만 설치
```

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

## 설정 (`.commitlintai.yml`)

저장소 루트에 아래 파일을 두면 동작을 조정할 수 있습니다. 파일이 없거나 값이 잘못되면 기본값을 사용합니다.

```yaml
enabled: true                # false면 훅이 아무 것도 하지 않고 그대로 통과
model: llama3.2               # 사용할 Ollama 모델
min_description_length: 10    # 이 길이 미만이면 부실한 메시지로 판단
```

## 개발

```bash
pip install -e ".[dev]"
pytest
```
