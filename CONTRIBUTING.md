# 기여 가이드

commit-lint-ai에 관심 가져주셔서 감사합니다. 작은 오타 수정부터 새 기능까지 모두 환영합니다.

## 시작하기 전에

이 프로젝트에는 타협하지 않는 설계 원칙 세 가지가 있습니다. PR을 준비하기 전에 확인해 주세요.

1. **로컬 우선** — diff와 코드는 로컬 Ollama 모델로만 분석하며, 기본 동작에서 외부 네트워크로 전송하지 않습니다.
2. **Fail-open** — 어떤 실패도 커밋을 막아서는 안 됩니다. 모든 실패 경로는 원본 메시지로 폴백하고 종료 코드 0으로 끝납니다.
3. **비강제 제안** — 형식을 검증·차단하지 않습니다. 최종 결정은 항상 사용자의 몫입니다.

배경은 [docs/architecture.md](docs/architecture.md)에, 하지 않기로 한 것들은 [docs/roadmap.md](docs/roadmap.md#하지-않을-것-non-goals)에 정리되어 있습니다.

## 무엇부터 하면 좋을까

- **[good first issue](https://github.com/mabyoungg/commit-lint-ai/labels/good%20first%20issue)** 라벨이 붙은 이슈
- [로드맵](docs/roadmap.md)의 `0.2.0` 항목 — 특히 `uninstall` 명령과 기존 훅 보호는 범위가 좁아 시작하기 좋습니다
- 사용하다 겪은 문제 — 버그 리포트도 훌륭한 기여입니다

큰 변경을 계획 중이라면 **먼저 이슈로 의논해 주세요.** 방향이 맞지 않아 작업이 헛되는 일을 막을 수 있습니다.

## 개발 환경

```bash
git clone https://github.com/mabyoungg/commit-lint-ai
cd commit-lint-ai
python -m venv .venv
source .venv/bin/activate       # Windows Git Bash는 .venv/Scripts/activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

자세한 내용은 [docs/development.md](docs/development.md)에 있습니다.

## 작업 절차

1. 저장소를 fork하고 브랜치를 만듭니다.

   ```bash
   git checkout -b feat/doctor-command
   ```

   브랜치 이름은 `feat/`, `fix/`, `docs/`, `refactor/`, `test/` 중 하나로 시작해 주세요.

2. 코드를 수정하고 **테스트를 함께 추가합니다.**

3. 테스트와 린트가 통과하는지 확인합니다. CI에서 검사하는 것과 같습니다.

   ```bash
   pytest
   ruff check .
   ruff format --check .
   ```

4. 동작을 바꿨다면 실제 저장소에서 한 번 확인합니다. 터미널 입력 처리나 콜드스타트 지연처럼 단위 테스트로 드러나지 않는 문제가 있습니다.

   ```bash
   commit-lint-ai init
   echo x > a.py && git add a.py
   git commit -m "fix"
   ```

5. 커밋하고 PR을 엽니다. CI가 린트, 12개 환경(Ubuntu / macOS / Windows × Python 3.10~3.13) 테스트, 배포 패키지 빌드를 검사합니다.

## 커밋 메시지

[Conventional Commits](https://www.conventionalcommits.org/)를 따릅니다.

```
<type>: <설명>
```

`feat` `fix` `docs` `refactor` `test` `chore` `perf` `build` `ci`

```
feat: add doctor command for diagnosing setup issues
fix: keep existing commit-msg hook when installing
docs: document the timeout setting
```

한 커밋은 **독립적으로 테스트가 통과하는 상태**여야 합니다. 여러 커밋으로 나눌 때 뒤 커밋에서 추가되는 함수를 앞 커밋이 import하면 그 시점의 트리가 깨집니다.

커밋 메시지에 생성 도구 서명이나 Co-authored-by 트레일러는 넣지 말아 주세요.

## 코드 스타일

주변 코드를 따라가는 것이 가장 좋은 기준입니다. 몇 가지 관례가 있습니다.

- 모든 모듈은 `from __future__ import annotations`로 시작하고 타입 힌트를 붙입니다.
- 공개 함수에는 docstring을 답니다. **무엇을 하는지보다 왜 그렇게 하는지**를 적어주세요. 이 프로젝트의 주석 대부분은 실측이나 버그에서 나온 배경 설명입니다.
- 새로 만드는 부수 효과(git 호출, LLM 호출, 사용자 입력)는 **주입 가능한 인자**로 받게 만들어 주세요. 테스트가 훨씬 쉬워집니다.
- 사용자에게 보이는 문자열은 한국어, 코드·주석의 식별자와 커밋 메시지는 영어입니다.
- 줄 길이는 100자를 기준으로 합니다(`ruff format`이 맞춰줍니다).
- 새로 만드는 폴백 경로에는 `debug()`로 이유를 남겨주세요. fail-open은 조용해서 안전하지만, 조용한 만큼 사용자가 원인을 알 수 없습니다.

## 테스트

- 버그 수정에는 **그 버그를 재현하는 테스트**를 반드시 함께 넣어주세요.
- 새 기능에는 정상 경로와 실패 경로를 모두 넣어주세요. 특히 실패 경로가 커밋을 막지 않는지 확인하는 테스트가 중요합니다.
- 테스트는 Ollama 없이 통과해야 합니다. LLM 호출은 `FakeChatClient` 같은 가짜 객체로 대체하세요.
- 테스트 이름은 `test_<대상>_<기대 동작>` 형태로, 무엇을 보장하는지 드러나게 지어주세요.
- 커버리지 하한선은 80%입니다. `pytest --cov`로 확인할 수 있습니다.

## 버그 리포트

[버그 리포트 템플릿](https://github.com/mabyoungg/commit-lint-ai/issues/new?template=bug_report.yml)을 사용해 주세요. **운영체제와 터미널 종류**가 특히 중요합니다 — 터미널마다 훅에서 사용자 입력을 읽는 방식이 달라 재현에 필수적인 정보입니다.

커밋이 **막히는** 문제는 fail-open 설계 위반이므로 최우선으로 처리합니다.

## 행동 강령

이 프로젝트는 [행동 강령](CODE_OF_CONDUCT.md)을 따릅니다. 참여하시는 분들은 이를 준수해 주시기 바랍니다.

## 라이선스

기여하신 내용은 프로젝트와 동일한 [MIT 라이선스](LICENSE)로 배포됩니다.
