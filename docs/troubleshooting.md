# 트러블슈팅

이 도구는 **어떤 문제가 생겨도 커밋을 막지 않도록** 설계되어 있습니다(fail-open). 뒤집어 말하면, 문제가 생겼을 때 요란하게 알리는 대신 조용히 넘어갑니다. 그래서 "아무 일도 일어나지 않는" 증상이 가장 흔합니다.

## 먼저 이것부터

대부분의 원인은 진단 명령 한 줄로 잡힙니다.

```bash
commit-lint-ai doctor
```

```
commit-lint-ai 진단

  [ok] 저장소        /path/to/repo
  [!!] 훅            .git/hooks/commit-msg 없음. `commit-lint-ai init`으로 설치하세요.
  [--] 설정          .commitlintai.yml 없음 (기본값 사용)
       enabled                True
       model                  llama3.2
       min_description_length 10
       timeout                10.0s
  [ok] Ollama        모델 1개 보유
  [!!] 모델          qwen2.5-coder 없음. `ollama pull qwen2.5-coder` 필요. 보유: llama3.2:latest

위의 [!!] 항목을 확인하세요.
```

`[!!]` 항목이 하나라도 있으면 종료 코드 1로 끝나므로 스크립트에서도 쓸 수 있습니다.

`doctor`가 깨끗한데도 문제가 있다면, 실제 커밋 경로에서 어느 단계를 왜 건너뛰었는지 볼 수 있습니다.

```bash
COMMIT_LINT_AI_DEBUG=1 git commit -m "fix"
```

```
commit-lint-ai[debug]: LLM 호출 실패 (model=llama3.2, timeout=10.0s): ConnectError: ...
```

이 환경변수는 진단 출력만 추가할 뿐 동작을 바꾸지 않습니다. 커밋은 여전히 막히지 않습니다.

아래는 항목별 수동 확인 절차입니다.

## 커밋할 때 아무 것도 안 뜬다

### 1. 훅이 설치되어 있는지 확인

```bash
cat .git/hooks/commit-msg
```

파일이 없거나 `commit-lint-ai check "$1"` 줄이 보이지 않으면 훅이 없는 것입니다. 해당 저장소에서 다시 설치하세요.

```bash
commit-lint-ai init
```

> 훅은 **저장소마다** 설치해야 합니다. `.git/hooks/`는 clone으로 복제되지 않으므로, 새로 clone한 저장소에서는 다시 `init`을 실행해야 합니다.

### 2. 메시지가 이미 충분히 구체적이지 않은지 확인

휴리스틱 필터를 통과한 메시지는 LLM을 부르지 않고 그대로 지나갑니다. 이게 정상 동작입니다. 확실히 테스트하려면 명백히 부실한 메시지로 시도하세요.

```bash
git commit -m "fix"
```

판정 기준은 [configuration.md](configuration.md#min_description_length)를 참고하세요.

### 3. staged 변경이 있는지 확인

```bash
git diff --cached --stat
```

staged 변경이 없으면 애초에 커밋이 만들어지지 않습니다.

### 4. 설정이 꺼져 있지 않은지 확인

```bash
cat .commitlintai.yml
```

`enabled: false`면 훅이 즉시 통과합니다.

### 5. Ollama가 실행 중인지 확인

```bash
ollama list
```

명령이 실패하면 Ollama 데몬이 떠 있지 않은 것입니다. 목록에 설정한 모델(`model` 키, 기본 `llama3.2`)이 없으면 받아야 합니다.

```bash
ollama pull llama3.2
```

### 6. `commit-lint-ai` 명령이 실제로 실행되는지 확인

```bash
commit-lint-ai --version
```

`command not found`가 나오면 설치 환경이 PATH에 없는 것입니다. venv에 설치했다면 그 venv를 activate한 상태에서만 명령이 잡힙니다. 이 문제를 피하려면 `pipx install`을 쓰세요 — 격리된 환경에 설치하면서 명령만 PATH에 올려줍니다.

훅 스크립트는 설치 시점의 절대 경로를 기억하고 있으므로, venv 경로가 바뀌지 않았다면 PATH와 무관하게 동작합니다. 반대로 **venv를 지우고 다시 만들었다면 훅에 박힌 경로가 죽은 경로가 되므로 `init`을 다시 실행**해야 합니다.

## 첫 커밋에서만 제안이 안 뜬다

모델이 메모리에서 내려간 뒤의 첫 호출은 모델 로딩 시간이 더해져 느립니다(llama3.2 3B 기준 약 3.7초). 기본 타임아웃 10초는 이를 감안한 값이지만, 더 크고 느린 모델이나 CPU-only 환경에서는 부족할 수 있습니다.

```yaml
# .commitlintai.yml
timeout: 30
```

`commit-lint-ai init`은 설치 직후 모델을 한 번 예열해 이 지연을 없앱니다. 예열을 건너뛰었다면 수동으로 한 번 불러두어도 됩니다.

```bash
ollama run llama3.2 "ping"
```

## 제안 프롬프트가 뜨는데 키 입력이 안 먹는다

훅은 git이 띄운 프로세스 안에서 실행되므로, 사용자 입력을 읽는 방법이 터미널마다 다릅니다. commit-lint-ai는 Windows 콘솔 방식과 표준 입력 방식을 동시에 시도해 먼저 응답하는 쪽을 씁니다. 그래도 입력이 안 되면 30초 뒤 자동으로 원본 메시지로 진행됩니다.

이 증상이 나오면 [이슈로 알려주세요](https://github.com/mabyoungg/commit-lint-ai/issues/new?template=bug_report.yml). **터미널 종류(Windows Terminal / cmd / PowerShell / Git Bash / VS Code 통합 터미널 등)를 꼭 적어주세요.** 재현에 가장 중요한 정보입니다.

## GUI Git 클라이언트나 IDE에서 제안이 안 뜬다

의도된 동작입니다. 표준 입력이 터미널이 아니면(GUI 클라이언트, CI, 스크립트) 물어볼 사람이 없다고 판단해 프롬프트를 띄우지 않고 조용히 통과시킵니다. 답할 수 없는 프롬프트를 띄웠다가 즉시 사라지는 것보다 낫기 때문입니다.

CI에서도 같은 이유로 아무 일도 일어나지 않습니다. `enabled: false`를 따로 설정할 필요가 없습니다.

## 한글이 깨져서 나온다

`commit-lint-ai`는 stdout/stderr를 UTF-8로 강제하고, git 출력도 UTF-8로 디코딩합니다. 그래도 깨진다면 터미널 자체의 인코딩 문제일 가능성이 큽니다. Windows cmd에서는 코드페이지를 바꿔보세요.

```
chcp 65001
```

파일 경로가 `\355\225\234...` 처럼 나온다면 그건 별개의 버그이므로 이슈로 알려주세요. 현재 버전은 `-z` 옵션으로 이 문제를 처리하고 있습니다.

## 이름이 바뀐 파일이 `+0/-0`으로 나온다

예전에 있던 버그이고 지금은 수정되어 있습니다. 최신 코드로 설치했는지 확인하세요.

```bash
commit-lint-ai --version
```

참고로 git은 유사도가 50% 미만이면 rename이 아니라 **삭제 + 추가**로 판단합니다. 파일 내용을 크게 바꾸면서 이름도 바꿨다면 `deleted` + `added`로 나오는 것이 정상입니다.

## 훅 때문에 커밋이 막힌다

**이건 심각한 버그입니다.** 이 도구는 어떤 경우에도 커밋을 막아서는 안 됩니다. 즉시 훅을 지워 작업을 계속하시고,

```bash
rm .git/hooks/commit-msg
```

[버그 리포트](https://github.com/mabyoungg/commit-lint-ai/issues/new?template=bug_report.yml)를 남겨주세요. 실행한 명령과 터미널에 출력된 내용 전부가 필요합니다.

급하게 훅 전체를 우회하려면 `--no-verify`를 쓸 수 있습니다.

```bash
git commit --no-verify -m "..."
```

리포트에는 `COMMIT_LINT_AI_DEBUG=1`을 켠 상태의 출력을 함께 넣어주시면 원인 파악이 훨씬 빠릅니다.

## 기존에 쓰던 commit-msg 훅이 안 돌아간다

`commit-lint-ai init`은 다른 도구의 훅을 지우지 않고 **백업**합니다. 설치할 때 아래 메시지가 나왔다면 원본은 그대로 남아 있습니다.

```
commit-lint-ai: 이미 있던 commit-msg 훅을 .git/hooks/commit-msg.backup로 백업했습니다.
```

되돌리려면 백업 파일을 원래 이름으로 옮기면 됩니다.

```bash
mv .git/hooks/commit-msg.backup .git/hooks/commit-msg
```

백업이 여러 개면 번호가 붙습니다(`commit-msg.backup`, `commit-msg.backup.1`, …). **번호 없는 것이 가장 오래된 백업**이며, 진짜 원본일 가능성이 높습니다.

두 훅을 함께 쓰고 싶다면 한쪽 스크립트에서 다른 쪽을 호출하면 됩니다. husky를 쓰는 저장소라면 `.husky/commit-msg`에 아래 줄을 추가하는 편이 낫습니다.

```sh
commit-lint-ai check "$1"
```

## 훅 제거

```bash
commit-lint-ai uninstall
```

다른 도구(husky, commitlint 등)가 설치한 훅은 실수로 지우지 않도록 보호됩니다. 그래도 지우려면 `--force`를 붙이세요.

```bash
commit-lint-ai uninstall --force
```

도구 자체를 지우려면 설치 방식에 맞춰 제거하세요.

```bash
pipx uninstall commit-lint-ai
```
