# commit-lint-ai

Staged diff를 로컬 LLM(Ollama)으로 분석해, 부실한 커밋 메시지에 더 명확한 메시지를 제안하는 비침습적 Git `commit-msg` 훅 도구입니다.

- 모든 분석은 로컬에서 수행되며 외부로 전송되지 않습니다.
- LLM 호출 실패/타임아웃 시에도 커밋은 항상 진행됩니다 (fail-open, non-blocking).

## 설치

```bash
uvx commit-lint-ai init
```

## 개발

```bash
pip install -e ".[dev]"
pytest
```
