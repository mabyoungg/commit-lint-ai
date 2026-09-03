# 아키텍처

commit-lint-ai는 Git의 `commit-msg` 훅으로 동작하는 단일 프로세스 CLI입니다. 커밋 경로 한가운데에 끼어들기 때문에, 모든 설계 판단은 **"실패해도 커밋을 막지 않는다"** 는 제약에서 출발합니다.

## 설계 원칙

| 원칙 | 의미 | 코드에서의 실현 |
|---|---|---|
| **로컬 우선** (Local-first) | diff와 코드는 로컬 Ollama 모델로만 분석하며 외부 네트워크로 전송하지 않는다 | `llm_client.py`는 `ollama.Client`만 사용하고 다른 HTTP 호출 경로가 없다 |
| **Fail-open** | 어떤 실패도 커밋을 막지 않는다 | 모든 실패 경로가 원본 메시지를 반환하고 종료 코드 0으로 끝난다 |
| **비강제 제안** | 형식을 검증·차단하지 않고 제안만 한다 | 최종 결정은 항상 사용자의 Enter/e/s 선택 |

commitlint 같은 도구가 **형식**을 강제하는 린터라면, commit-lint-ai는 **내용**의 구체성을 돕는 제안기입니다. 자세한 비교는 [comparison.md](comparison.md)를 참고하세요.

## 전체 흐름

```mermaid
sequenceDiagram
    participant U as 사용자
    participant G as git
    participant H as commit-msg 훅
    participant C as commit-lint-ai check
    participant O as Ollama (로컬)

    U->>G: git commit -m "fix"
    G->>H: .git/hooks/commit-msg COMMIT_EDITMSG
    H->>C: commit-lint-ai check "$1"

    C->>C: 1. load_config (.commitlintai.yml)
    alt enabled: false
        C-->>G: 원본 메시지 유지, exit 0
    end

    C->>C: 2. needs_llm_suggestion (휴리스틱)
    alt 충분히 구체적인 메시지
        C-->>G: LLM 호출 없이 통과, exit 0
    end

    C->>C: 3. stdin이 tty인가?
    alt CI / GUI 클라이언트 등 비대화형
        C-->>G: 조용히 통과, exit 0
    end

    C->>G: 4. git diff --cached --numstat -z / --name-status -z
    G-->>C: staged 변경 요약
    C->>O: 5. chat(model, diff 요약 + 원본 메시지)
    alt 타임아웃 / Ollama 미실행
        O--xC: 실패
        C-->>G: 원본 메시지 유지, exit 0
    end
    O-->>C: 제안 메시지

    C->>U: 6. 제안 표시 + [Enter]/[e]/[s]
    U-->>C: 선택
    C->>G: COMMIT_EDITMSG 첫 줄만 교체 (또는 그대로)
    G-->>U: 커밋 완료
```

## 모듈 구성

```
src/commit_lint_ai/
├── cli.py              # click 진입점 (init, check, uninstall, doctor). stdout UTF-8 강제
├── hook.py             # 커밋 시점의 최종 메시지 결정 로직 + 워치독
├── installer.py        # commit-msg 훅 설치·제거와 기존 훅 백업
├── diagnostics.py      # doctor 명령의 환경 진단
├── heuristic_filter.py # LLM 호출 여부를 정하는 경량 규칙 엔진
├── diff_analyzer.py    # staged diff 파싱, 파일별 요약과 변경 줄 발췌
├── llm_client.py       # Ollama 호출, 프롬프트, 모델 예열
├── config.py           # .commitlintai.yml 파싱 및 기본값
├── git.py              # git 서브프로세스 실행 공통 처리
├── prompt_io.py        # 터미널별 사용자 입력 읽기
└── debug.py            # 폴백 이유를 알려주는 선택적 진단 출력
```

의존 방향은 한 방향입니다. `cli → hook → {heuristic_filter, diff_analyzer, llm_client, config, prompt_io} → git`. `installer`와 `diagnostics`는 `cli`에서만 부릅니다. `installer`는 `git` 외에는 아무것도 import하지 않습니다 — **설치는 사람이 명령을 칠 때 한 번, 판단은 매 커밋마다** 실행되는 별개의 경로라 파일을 나눴습니다. `debug`는 어느 모듈에서나 부르지만 아무것도 import하지 않는 말단이라 이 흐름을 흐트러뜨리지 않습니다. 순환 의존이 없어 각 모듈을 독립적으로 테스트할 수 있고, `hook.decide_final_message()`는 diff 조회·LLM 호출·프롬프트·설정을 **전부 주입 가능한 인자**로 받기 때문에 실제 git이나 Ollama 없이도 전 분기를 검증할 수 있습니다.

### 모듈별 역할

**`heuristic_filter.py`** — LLM을 부르기 전에 값싼 규칙으로 먼저 거릅니다. 이 단계가 이 프로젝트의 핵심 최적화입니다. 대부분의 커밋 메시지는 이미 충분히 구체적이므로, 여기서 걸러내면 LLM 호출과 그에 따른 수백 ms~수 초의 지연을 아예 발생시키지 않습니다. 판정 기준은 세 가지입니다.

1. 메시지가 비어 있음
2. 설명 부분이 `fix`, `wip`, `update` 같은 관용적 모호 단어 하나뿐임
3. 설명 부분의 길이가 `min_description_length` 미만

Conventional Commits 접두사(`feat:`, `fix(auth)!:` 등)는 정규식으로 떼어낸 뒤 **설명 부분만** 길이를 잽니다. `fix: ok`가 짧다고 판정되어야지, `fix:` 다섯 글자가 길이에 보태져서는 안 되기 때문입니다.

**`diff_analyzer.py`** — `git diff --cached`를 두 번(`--numstat`, `--name-status`) 실행해 경로·상태·증감 수치를 합치고, 원본 diff에서 **실제로 바뀐 줄**을 뽑아 함께 넘깁니다. 두 명령 모두 `-z`로 실행하는데, 여기에는 실측으로 발견한 두 가지 이유가 있습니다.

- 기본 출력은 비 ASCII 경로를 `"src/\355\225\234\352\270\200.py"` 같은 octal escape로 감싸버립니다. 이 문자열이 사용자 화면과 LLM 프롬프트에 그대로 들어가면 양쪽 모두 파일을 식별할 수 없습니다.
- 이름이 바뀐 파일은 `--numstat`이 경로를 `old.py => new.py`(또는 `src/{old.py => new.py}`) 형태로 합쳐서 출력합니다. `--name-status`의 경로와 문자열이 달라져 매칭에 실패하고, 결과적으로 모든 rename이 `+0/-0`으로 보고됩니다.

`-z`는 필드를 NUL로 구분하고 escape를 하지 않으므로 두 문제를 동시에 해결합니다.

여기에 더해 원본 diff에서 **실제로 바뀐 줄**을 뽑아 함께 넘깁니다. 경로와 증감 수치만으로는 모델이 무엇이 바뀌었는지 알 수 없어, 제안이 "파일을 수정했다" 수준의 뻔한 문장으로 수렴하기 때문입니다. 발췌에 담는 것은 `+`/`-` 줄과, 함수 문맥이 붙어 있는 경우의 hunk 헤더뿐입니다. 문맥 없는 줄 번호(`@@ -1,5 +1,7 @@`)는 모델에게 아무 정보도 주지 않으므로 버립니다.

발췌를 넣는 순간 반대 방향의 문제가 생깁니다. diff가 크면 프롬프트가 모델의 컨텍스트를 넘고, 정작 중요한 내용이 뒤로 밀립니다. 그래서 네 겹의 상한을 둡니다.

| 상한 | 값 | 막으려는 것 |
|---|---|---|
| 발췌 총량 | 4,000자 | 프롬프트가 컨텍스트를 넘는 것 |
| 파일 목록 | 50개 | 헤더는 발췌 예산과 별개로 쌓인다 |
| 한 줄 | 160자 | 압축된 JS 한 줄이 예산을 통째로 먹는 것 |
| 파일당 최소 | 200자 | 균등 분배만 하면 파일 50개에서 파일당 80자가 되어 아무 정보도 안 남는다 |

예산은 파일 수로 나눠 배분하되 앞선 파일이 덜 쓴 몫을 뒤 파일이 이어받고, 잘려나간 줄 수와 파일 수는 `… (10개 파일 더)`처럼 **명시합니다.** 잘렸다는 사실을 감추면 사용자가 제안이 부실한 이유를 알 수 없기 때문입니다. 실제 압축 효과는 [benchmarks.md](benchmarks.md)에 있습니다.

**`prompt_io.py`** — 훅은 git이 띄운 프로세스 안에서 실행되므로 표준 입력 환경이 터미널마다 다릅니다. Windows 콘솔(cmd/PowerShell)에서는 `CONIN$`를 직접 열어야 읽히고, MinTTY(Git Bash)에서는 `sys.stdin`이 정상 동작합니다. 어느 쪽인지 미리 판별하기 어려워, **두 방식을 각각 서브프로세스로 띄워 먼저 응답하는 쪽을 채택**합니다. 30초 안에 아무 응답이 없으면 `EOFError`를 던져 원본 메시지로 폴백합니다.

**`installer.py`** — 훅을 설치·제거합니다. 다른 도구의 `commit-msg` 훅이 이미 있으면 **설치를 거부하는 대신 `commit-msg.backup`으로 옮깁니다.** 거부하면 `--force`를 요구하게 되어 `init`의 정상 경로가 막히는데, 백업하면 아무것도 잃지 않으면서 흐름도 끊기지 않기 때문입니다. 백업이 이미 있으면 덮어쓰지 않고 번호를 붙여(`commit-msg.backup.1`) **가장 오래된 백업**을 지킵니다. 여러 번 `init`을 실행했을 때 맨 처음 것이 진짜 원본일 가능성이 높기 때문입니다. 우리가 설치한 훅 위에 재설치할 때는 되살릴 내용이 없으므로 백업하지 않습니다.

훅 스크립트를 **만드는** 함수와 거기 박아둔 경로를 **되읽는** 함수(`baked_cli_path`)를 이 모듈에 함께 둔 것은, 떨어뜨려 놓으면 스크립트 형식을 바꿀 때 한쪽만 남아 조용히 어긋나기 때문입니다.

**`git.py`** — `subprocess.run`을 `encoding="utf-8", errors="replace"`로 고정합니다. Windows에서 `text=True`만 쓰면 시스템 로케일 코드페이지(cp949 등)로 디코딩을 시도해 한글 경로에서 `UnicodeDecodeError`가 발생합니다. 실패는 전부 `GitCommandError` 하나로 모아 호출 측이 단일 지점에서 폴백할 수 있게 합니다.

## Fail-open 다층 방어

훅이 커밋을 막는 사고를 막기 위해 서로 독립적인 안전장치를 겹쳐 두었습니다. 앞 단계가 뚫려도 뒤 단계가 받아냅니다.

| 층 | 위치 | 방어 대상 |
|---|---|---|
| 1 | 훅 셸 스크립트 (`installer.py:_build_hook_script`) | 도구가 삭제되었거나 PATH에 없음 → 스크립트가 무조건 `exit 0` |
| 2 | `run_check`의 `except Exception` | 예상 못 한 모든 예외 |
| 3 | `suggest_commit_message`의 `except Exception` → `None` | Ollama 미실행, 모델 없음, 응답 형식 이상 |
| 4 | `ollama.Client(timeout=...)` | LLM 응답 지연 (기본 10초) |
| 5 | `tty_prompt`의 자체 타임아웃 | 사용자가 자리를 비움 (30초) |
| 6 | `_arm_watchdog` → `os._exit(0)` | 위 전부를 통과하고도 멈춘 경우 (90초) |
| 7 | `load_config`의 폴백 | 설정 파일 문법 오류 |

워치독이 `os._exit(0)`을 쓰는 것은 정리 작업 없이 즉시 끝내기 위해서입니다. 이 시점까지 커밋 메시지 파일은 아직 수정되지 않았으므로, 강제 종료되어도 원본 메시지 그대로 커밋이 진행됩니다. 파일 쓰기는 사용자가 선택을 마친 뒤 마지막에 단 한 번 일어납니다.

## 훅 스크립트가 절대 경로를 박아두는 이유

`commit-lint-ai init`은 설치 시점에 `shutil.which("commit-lint-ai")`로 찾은 **절대 경로**를 훅 스크립트에 기록합니다. 훅은 나중에 전혀 다른 PATH 환경(GUI git 클라이언트, IDE, 다른 셸)에서 실행될 수 있는데, 그때 PATH에 도구가 없으면 훅이 실패합니다. 절대 경로를 우선 시도하고, 그 경로가 사라졌으면 PATH를 다시 뒤지고, 둘 다 실패하면 아무 것도 하지 않고 `exit 0`으로 끝나는 3단 구조입니다.

```sh
#!/bin/sh
CMD="/absolute/path/to/commit-lint-ai"
if [ -n "$CMD" ] && [ -x "$CMD" ]; then
  "$CMD" check "$1"
elif command -v commit-lint-ai >/dev/null 2>&1; then
  commit-lint-ai check "$1"
fi
exit 0
```

## 관련 문서

- [설정 레퍼런스](configuration.md)
- [트러블슈팅](troubleshooting.md)
- [개발 가이드](development.md)
- [성능 실측](benchmarks.md)
