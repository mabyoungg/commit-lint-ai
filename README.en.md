# commit-lint-ai

[![CI](https://github.com/mabyoungg/commit-lint-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/mabyoungg/commit-lint-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

**[한국어](README.md)** | English

A non-blocking Git `commit-msg` hook that analyzes your staged diff with a **local** LLM (Ollama) and suggests a clearer Conventional Commits message when yours is vague.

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

- **Local-first** — All analysis runs on a local Ollama model. Your diff never leaves the machine. No API keys, no tokens, no telemetry.
- **Non-intrusive** — It suggests, it doesn't enforce. You choose with Enter / `e` / `s`.
- **Never blocks a commit** — Ollama down, model missing, slow response, no terminal: every failure path falls back to your original message and exits 0.
- **Fast where it matters** — A cheap heuristic filter runs first, so already-descriptive messages skip the LLM entirely. Most commits see no added latency at all.

## Why not just use an AI commit generator?

Tools like `aicommits` read your diff and write the whole message for you. Two problems:

1. **A diff tells you *what* changed, not *why*.** "Fix login failure reported by a customer" exists nowhere in the diff. Throwing away the message you wrote throws away that context.
2. **Most of them ship your code to a cloud API.** That alone rules them out in many workplaces.

commit-lint-ai passes your original message *into* the prompt so the intent survives, runs entirely on your machine, and leaves the final call to you. See [docs/comparison.md](docs/comparison.md) for a full comparison with commitlint, commitizen, and aicommits.

## Requirements

- Python 3.10+
- Git (on Windows, the `sh` bundled with Git for Windows is used)
- [Ollama](https://ollama.com) running, with your model pulled

```bash
ollama pull llama3.2
```

Works on Windows, macOS, and Linux.

## Install

`pipx` is recommended: it installs into an isolated environment while keeping the `commit-lint-ai` command on your PATH, which the hook needs.

```bash
git clone https://github.com/mabyoungg/commit-lint-ai
cd commit-lint-ai
pipx install .
```

> Not on PyPI yet — see the [roadmap](docs/roadmap.md).

## Usage

Install the hook in any Git repository. By default the model is warmed up once so your first commit isn't slow.

```bash
commit-lint-ai init                # install hook + warm up the model
commit-lint-ai init --no-warm-up   # install hook only
```

> If another tool's `commit-msg` hook is already there (husky, commitlint), it is **backed up automatically** to `commit-msg.backup` before installing. The backed-up hook no longer runs — move it back to restore it.

Then just commit as usual. Nothing happens unless your message looks vague.

Check your setup at any time:

```bash
commit-lint-ai doctor
```

To remove the hook (hooks installed by other tools are protected; use `--force` to override):

```bash
commit-lint-ai uninstall
```

## How it works

Every step below falls back to your original message on failure.

1. **Config** — `enabled: false` in `.commitlintai.yml` short-circuits everything.
2. **Heuristics** — Flags a message if it's empty, is a single vague word (`fix`, `wip`, `update`, …), or its description is shorter than `min_description_length`. Conventional Commits prefixes are excluded from the length check. Anything else passes without calling the LLM.
3. **Interactivity check** — If stdin isn't a TTY (CI, GUI Git clients), it passes silently rather than prompting nobody.
4. **Suggestion** — Sends a summary of staged changes — per-file status, line counts, and **an excerpt of the lines that actually changed** — plus your original message to the local model. The excerpt is capped at 4,000 characters, so even a fifty-file commit keeps the prompt small. Gives up after `timeout` (default 10s).
5. **Your choice** — Enter / `e` / `s`. Falls back after 30s of no input.

A 90-second watchdog wraps the whole process. It exits 0 no matter what, so this tool cannot block your commits.

See [docs/architecture.md](docs/architecture.md) for the design, including the seven independent fail-open layers.

Fail-open is safe but quiet. To find out why nothing happened, turn on diagnostics — it still never blocks a commit:

```bash
COMMIT_LINT_AI_DEBUG=1 git commit -m "fix"
```

## Configuration (`.commitlintai.yml`)

Optional. Place it at the repository root; defaults apply if it's missing or invalid.

```yaml
enabled: true                 # false disables the hook entirely
model: llama3.2               # any model from `ollama list`
min_description_length: 10    # shorter descriptions get flagged
timeout: 10                   # seconds to wait for the LLM
language: en                  # language of the suggested message (en, ko)
scopes: [auth, api, db]       # scopes your team uses, so the model picks one
```

Set `language: ko` to get Korean descriptions; the Conventional Commits type stays English either way. Quality depends heavily on the model — the default llama3.2 (3B) is weak in Korean, so pair it with a stronger multilingual model such as `qwen2.5`.

With `scopes` set, the model picks from your list and omits the scope rather than inventing one when none fits. If a format rule must always hold, enforce it with a validator like commitlint — this tool only suggests.

Full reference: [docs/configuration.md](docs/configuration.md).

## Performance

Measured with llama3.2 (3.2B, Q4_K_M) on Windows 11:

| Situation | Added latency |
|---|---|
| Descriptive message (skips LLM) | process startup only |
| Vague message, model resident | ~0.45 s |
| Vague message, cold start | ~3.7 s |
| Ollama unavailable | immediate fallback |

Running this repository's own 22 commit messages through the heuristic filter: **0 flagged, 22 skipped.** Numbers and reproduction steps: [docs/benchmarks.md](docs/benchmarks.md).

## Documentation

| | |
|---|---|
| [Architecture](docs/architecture.md) | Design principles, module map, fail-open layers |
| [Configuration](docs/configuration.md) | Every `.commitlintai.yml` key |
| [Troubleshooting](docs/troubleshooting.md) | "Nothing happens when I commit" and friends |
| [Development](docs/development.md) | Setup, tests, common tasks |
| [Comparison](docs/comparison.md) | vs. commitlint, commitizen, aicommits |
| [Benchmarks](docs/benchmarks.md) | Measured latency and skip rates |
| [Roadmap](docs/roadmap.md) | What's next, and what this tool won't become |

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Good starting points are listed in the [roadmap](docs/roadmap.md#020--사용성).

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

Tests pass without Ollama installed; LLM calls are faked.

## Privacy

Your code stays on your machine. The only network connection this tool makes is to your local Ollama daemon. Details: [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
