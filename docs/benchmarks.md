# 성능 실측

이 문서의 수치는 실제 측정값입니다. 재현 방법도 함께 적어두었으니 다른 환경에서 확인해 보셔도 됩니다.

## 측정 환경

| | |
|---|---|
| OS | Windows 11 Pro (26100) |
| 모델 | `llama3.2:latest` — 3.2B, Q4_K_M, 2.0 GB |
| 런타임 | Ollama, 로컬 실행 |
| 버전 | commit-lint-ai 0.1.0 |

하드웨어에 따라 절대값은 달라집니다. 중요한 것은 **콜드/웜의 차이**, **휴리스틱 필터가 걸러내는 비율**, **요약의 압축률**이며, 이 경향들은 환경이 바뀌어도 유지됩니다.

## 1. LLM 응답 시간 — 콜드 vs 웜

`suggest_commit_message()` 호출부터 제안 문자열을 받기까지의 벽시계 시간입니다. 콜드 측정은 매 회차 전에 `keep_alive: 0`으로 모델을 메모리에서 내린 뒤 실행했습니다.

| 회차 | 콜드 (모델 로딩 포함) | 웜 (모델 상주) |
|---|---|---|
| 1 | 3.68 s | 0.49 s |
| 2 | 3.73 s | 0.50 s |
| 3 | 3.66 s | 0.37 s |
| **평균** | **3.69 s** | **0.45 s** |

차이의 대부분은 추론이 아니라 **2 GB 모델을 메모리에 올리는 시간**입니다. 그래서 첫 커밋만 느리고 이후로는 체감되지 않습니다.

### 이 측정이 바꾼 것

초기 기본 타임아웃은 3초였습니다. 위 수치는 그 값으로는 **콜드스타트 시 100% 실패**한다는 뜻입니다. 더 나쁜 것은, fail-open 설계 때문에 실패가 조용히 일어난다는 점이었습니다 — 사용자 입장에서는 "가끔 제안이 안 뜬다"로만 보입니다.

그래서 두 가지를 바꿨습니다.

1. 기본 타임아웃을 **10초**로 상향 (`fix: raise the default LLM timeout to 10 seconds`)
2. 환경에 맞게 조정할 수 있도록 `timeout`을 설정 키로 노출 (`feat: make the LLM timeout configurable`)

수정 후 콜드 상태에서 다시 측정한 결과 3.63 s / 3.50 s로 정상적으로 제안이 생성됐습니다.

7B 이상 모델이나 CPU-only 환경에서는 로딩 시간이 더 길어지므로 `timeout: 30` 정도를 권합니다.

### 재현 방법

```python
import time, ollama
from commit_lint_ai.llm_client import suggest_commit_message

c = ollama.Client(timeout=60)
c.chat(model="llama3.2", messages=[{"role": "user", "content": "ping"}], keep_alive=0)  # 언로드

t = time.perf_counter()
print(suggest_commit_message("modified: src/auth.py (+2/-0)", "fix", timeout=60))
print(f"{time.perf_counter() - t:.2f} s")
```

## 2. 휴리스틱 필터가 걸러내는 비율

**대부분의 커밋에서는 LLM이 아예 호출되지 않습니다.** 이게 이 도구가 느리지 않은 이유입니다.

이 저장소 자신의 커밋 이력 전체를 휴리스틱 필터에 넣어본 결과입니다.

| | |
|---|---|
| 검사한 커밋 메시지 | 48개 |
| LLM 호출 대상으로 판정 | **0개** |
| LLM 호출 없이 통과 | **48개 (100%)** |

Conventional Commits를 지키는 저장소에서는 사실상 모든 커밋이 LLM을 건너뜁니다. 즉 **평소 커밋 속도에 아무 영향이 없고**, 정말 `fix`나 `wip` 같은 메시지를 썼을 때만 개입합니다.

### 재현 방법

```python
import subprocess
from commit_lint_ai.heuristic_filter import needs_llm_suggestion

msgs = subprocess.run(
    ["git", "log", "--format=%s"], capture_output=True, text=True, encoding="utf-8"
).stdout.splitlines()
msgs = [m for m in msgs if m.strip()]
flagged = [m for m in msgs if needs_llm_suggestion(m)]
print(f"total={len(msgs)} flagged={len(flagged)} skipped={len(msgs) - len(flagged)}")
```

## 3. 큰 커밋의 요약 압축

발췌를 프롬프트에 넣으면 diff가 클 때 모델의 컨텍스트를 넘길 위험이 생깁니다. 파일 60개 × 300줄짜리 커밋으로 실측한 결과입니다.

| | |
|---|---|
| 파일 수 | 60개 |
| 원본 `git diff --cached` | **464,100자** |
| LLM에 전달되는 요약 | **4,884자** |
| 압축률 | 약 **1/95** |

요약이 예산(4,000자)보다 조금 큰 것은 파일 헤더가 발췌 예산과 별개로 쌓이기 때문이며, 그래서 파일 목록에도 50개 상한을 둡니다. 51개째부터는 `… (10개 파일 더)`로 알립니다.

### 재현 방법

```python
from commit_lint_ai.diff_analyzer import get_staged_diff, summarize_staged_changes

raw = get_staged_diff()
summary = summarize_staged_changes()
print(f"{len(raw):,} -> {len(summary):,}")
```

## 4. 휴리스틱 판정 자체의 비용

10만 회 반복 측정 결과 **호출당 약 0.84 µs**입니다.

정규식 매칭과 집합 조회뿐이라 사실상 공짜입니다. 프로세스 시작 오버헤드에 완전히 묻히는 수준이므로, "LLM을 안 부르는 커밋"에서 이 도구가 추가하는 지연은 파이썬 인터프리터 기동 시간이 전부입니다.

### 재현 방법

```python
import time
from commit_lint_ai.heuristic_filter import needs_llm_suggestion

t = time.perf_counter()
for _ in range(100_000):
    needs_llm_suggestion("feat: add model warm-up option to init command")
print(f"{(time.perf_counter() - t) / 100_000 * 1e6:.2f} us/call")
```

## 정리

| 상황 | 추가 지연 | 빈도 |
|---|---|---|
| 구체적인 메시지 (휴리스틱 통과) | 프로세스 기동 시간뿐 | **대부분** |
| 부실한 메시지 + 모델 상주 | 약 0.45 s | 가끔 |
| 부실한 메시지 + 콜드스타트 | 약 3.7 s | 드묾 (`init`의 예열로 완화) |
| Ollama 미실행 / 모델 없음 | 즉시 폴백 | — |

`commit-lint-ai init`이 설치 직후 모델을 예열하는 이유가 표의 세 번째 줄입니다. 사용자가 이 도구를 처음 만나는 순간이 가장 느린 경로가 되지 않도록 하기 위한 것입니다.

요약 압축(464KB → 4.9KB)은 지연이 아니라 **제안 품질**을 지키기 위한 장치입니다. 프롬프트가 컨텍스트를 넘으면 모델이 diff를 못 보고 지어내기 시작하기 때문입니다.
