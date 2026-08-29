# 변경 이력

이 파일의 형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를 따르며, 버전 번호는 [유의적 버전](https://semver.org/lang/ko/)을 따릅니다.

## [Unreleased]

계획된 작업은 [로드맵](docs/roadmap.md)을 참고하세요.

### 추가됨

- **diff 발췌 전달** — LLM에 파일 경로와 증감 수치만 넘기던 것을 고쳐, 실제로 추가·삭제된 줄과 hunk의 함수 문맥(`@@ def login(...)`)을 함께 전달합니다. 무엇이 바뀌었는지 모르는 상태에서는 모델이 그럴듯한 문장을 지어낼 수밖에 없었습니다.
- **큰 커밋 압축** — 발췌 전체에 4,000자, 파일 목록에 50개 상한을 두고 파일별로 예산을 배분합니다. 생략된 줄 수와 파일 수를 함께 알려 잘려나갔다는 사실을 감추지 않습니다. 460KB짜리 diff가 약 4.9KB 요약으로 줄어듭니다.
- **기존 훅 보호** — `init`이 다른 도구(husky, commitlint 등)의 `commit-msg` 훅을 덮어쓰지 않고 `commit-msg.backup`으로 옮긴 뒤 설치하며, 백업 위치를 알려줍니다. 기존 백업이 있으면 덮어쓰지 않고 번호를 붙여(`commit-msg.backup.1`) 가장 오래된 백업을 지킵니다. 자신이 설치한 훅 위에 재설치할 때는 백업하지 않습니다.
- **`commit-lint-ai doctor`** — 저장소·훅 설치 상태·훅에 기록된 실행 파일 경로·설정 값·Ollama 응답 여부·모델 존재 여부를 한 번에 진단합니다. 문제가 있으면 종료 코드 1로 끝나 스크립트에서도 쓸 수 있습니다.
- **`commit-lint-ai uninstall`** — 훅을 제거합니다. 다른 도구(husky, commitlint 등)가 설치한 훅은 표식을 확인해 보호하며, `--force`로만 강제 제거합니다.
- **`COMMIT_LINT_AI_DEBUG` 환경변수** — 폴백이 일어난 이유를 stderr로 출력합니다. fail-open 동작은 그대로이며, 진단 출력 자체가 실패해도 커밋을 막지 않습니다.
- `.gitattributes` — 줄바꿈을 LF로 정규화합니다. 훅 스크립트가 CRLF면 POSIX `sh`가 실행하지 못합니다.
- CI에 린트 잡(`ruff check` + `ruff format --check`)과 배포 패키지 빌드 잡(`python -m build` + `twine check`)을 추가했습니다.
- 패키지 메타데이터에 classifiers, keywords, 프로젝트 URL을 추가했습니다.

### 변경됨

- 시스템 프롬프트가 발췌 형식(`+`/`-`/`@@`)을 설명하고, 작성자의 원본 메시지를 버리지 말고 구체화하도록 지시합니다.
- ruff를 도입하고 전 코드를 정리했습니다. `BLE001`(광범위한 `except`)은 켜 둔 채, fail-open을 위해 의도적으로 필요한 지점에만 사유를 적은 `noqa`를 남겼습니다.
- 테스트 커버리지 측정을 추가하고 하한선을 80%로 강제합니다.
- 테스트 72개 → 115개.

## [0.1.0] - 2026-08-26

첫 릴리스입니다. 커밋 시점에 staged diff를 로컬 LLM으로 분석해, 부실한 커밋 메시지에 더 명확한 메시지를 제안하는 비침습적 `commit-msg` 훅입니다.

### 추가됨

- `commit-lint-ai init` — 저장소에 `commit-msg` 훅 설치. 설치 시점의 절대 경로를 훅에 기록해 PATH 구성이 달라져도 동작합니다.
- `commit-lint-ai check <file>` — 훅이 호출하는 검사 진입점.
- **휴리스틱 1차 필터** — 빈 메시지, `fix`/`wip`/`update` 같은 모호 단어, 짧은 설명을 걸러냅니다. Conventional Commits 접두사는 길이 계산에서 제외합니다. 이 단계를 통과한 메시지는 LLM을 호출하지 않고 그대로 지나갑니다.
- **staged diff 요약** — 파일별 상태와 증감 줄 수를 파싱해 LLM 프롬프트에 전달합니다.
- **로컬 Ollama 기반 제안 생성** — 원본 메시지를 함께 전달해 작성자의 의도를 보존합니다.
- **대화형 선택** — `[Enter]` 제안 채택 / `[e]` 직접 수정 / `[s]` 원본 유지.
- **모델 예열** — `init`이 설치 직후 모델을 한 번 로드해 첫 커밋의 콜드스타트 지연을 없앱니다. `--no-warm-up`으로 생략할 수 있습니다.
- **`.commitlintai.yml` 설정** — `enabled`, `model`, `min_description_length`, `timeout`. 파일이 없거나 값이 잘못되면 기본값으로 폴백합니다.
- **7겹 fail-open 안전장치** — 훅 스크립트의 무조건 `exit 0`, 최상위 예외 처리, LLM 호출 실패 폴백, LLM 타임아웃(10초), 프롬프트 타임아웃(30초), 프로세스 워치독(90초), 설정 폴백.
- **비대화형 환경 감지** — 표준 입력이 터미널이 아니면(CI, GUI git 클라이언트) 프롬프트를 띄우지 않고 조용히 통과합니다.
- Windows / macOS / Linux 지원, 테스트 72개.

### 수정됨

- **이름이 바뀐 파일의 증감 줄 수가 항상 `+0/-0`으로 표시되던 문제** — `git diff --numstat`이 rename 경로를 `old => new` 형태로 합쳐 출력해 `--name-status`의 경로와 매칭되지 않았습니다. 두 명령을 `-z`로 실행해 해결했습니다.
- **비 ASCII 파일 경로가 octal escape로 깨지던 문제** — 한글 파일명이 `"src/\355\225\234..."` 형태로 사용자 화면과 LLM 프롬프트에 전달되고 있었습니다. `-z`로 해결했습니다.
- **한글 경로에서 `UnicodeDecodeError`가 발생하던 문제** — git 출력을 시스템 로케일 코드페이지(Windows의 cp949 등)로 디코딩하고 있었습니다. UTF-8로 고정했습니다.
- **콜드스타트마다 제안이 사라지던 문제** — 기본 LLM 타임아웃 3초는 모델 로딩 시간(llama3.2 3B 기준 약 3.7초)에 못 미쳐, 모델이 언로드된 뒤 첫 커밋에서 항상 실패했습니다. 기본값을 10초로 올리고 설정 키로 노출했습니다. 실측치는 [benchmarks.md](docs/benchmarks.md)에 있습니다.
- **터미널에 따라 제안 프롬프트의 키 입력이 먹지 않던 문제** — Windows 콘솔과 MinTTY의 입력 경로가 달라, 두 방식을 동시에 시도해 먼저 응답하는 쪽을 쓰도록 했습니다.
- **PATH에 도구가 없을 때 훅이 커밋을 막던 문제** — 훅 스크립트가 어떤 경우에도 `exit 0`으로 끝나도록 했습니다.
- **한글 출력이 깨지던 문제** — stdout/stderr를 UTF-8로 강제합니다.

[Unreleased]: https://github.com/mabyoungg/commit-lint-ai/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/mabyoungg/commit-lint-ai/releases/tag/v0.1.0
