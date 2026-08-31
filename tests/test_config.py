from __future__ import annotations

from pathlib import Path

from commit_lint_ai.config import Config, load_config
from commit_lint_ai.heuristic_filter import MIN_DESCRIPTION_LENGTH
from commit_lint_ai.llm_client import DEFAULT_LANGUAGE, DEFAULT_MODEL, DEFAULT_TIMEOUT


def test_load_config_returns_defaults_when_file_missing(tmp_path: Path) -> None:
    config = load_config(cwd=str(tmp_path))

    assert config == Config(
        enabled=True,
        model=DEFAULT_MODEL,
        min_description_length=MIN_DESCRIPTION_LENGTH,
        timeout=DEFAULT_TIMEOUT,
        language=DEFAULT_LANGUAGE,
    )


def test_load_config_reads_timeout(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("timeout: 30\n", encoding="utf-8")

    config = load_config(cwd=str(tmp_path))

    assert config.timeout == 30.0


def test_load_config_falls_back_to_defaults_on_invalid_timeout(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("timeout: soon\n", encoding="utf-8")

    assert load_config(cwd=str(tmp_path)) == Config()


def test_load_config_reads_values_from_yaml(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text(
        "enabled: false\nmodel: qwen2.5-coder\nmin_description_length: 20\n",
        encoding="utf-8",
    )

    config = load_config(cwd=str(tmp_path))

    assert config == Config(enabled=False, model="qwen2.5-coder", min_description_length=20)


def test_load_config_fills_missing_keys_with_defaults(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("model: mistral\n", encoding="utf-8")

    config = load_config(cwd=str(tmp_path))

    assert config.model == "mistral"
    assert config.enabled is True
    assert config.min_description_length == MIN_DESCRIPTION_LENGTH


def test_load_config_falls_back_to_defaults_on_invalid_yaml(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("enabled: [this is: not valid", encoding="utf-8")

    assert load_config(cwd=str(tmp_path)) == Config()


def test_load_config_falls_back_to_defaults_when_not_a_mapping(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("- just\n- a\n- list\n", encoding="utf-8")

    assert load_config(cwd=str(tmp_path)) == Config()


def test_load_config_falls_back_to_defaults_on_wrong_value_type(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text(
        "min_description_length: not-a-number\n", encoding="utf-8"
    )

    assert load_config(cwd=str(tmp_path)) == Config()


def test_load_config_reads_language(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("language: ko\n", encoding="utf-8")

    assert load_config(cwd=str(tmp_path)).language == "ko"


def test_load_config_defaults_language_to_english(tmp_path: Path) -> None:
    assert load_config(cwd=str(tmp_path)).language == DEFAULT_LANGUAGE


def test_load_config_reads_scopes(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("scopes: [auth, api, db]\n", encoding="utf-8")

    assert load_config(cwd=str(tmp_path)).scopes == ("auth", "api", "db")


def test_load_config_defaults_scopes_to_empty(tmp_path: Path) -> None:
    assert load_config(cwd=str(tmp_path)).scopes == ()


def test_load_config_rejects_scopes_written_as_a_bare_string(tmp_path: Path) -> None:
    """`scopes: auth`를 list()에 넘기면 'a','u','t','h'로 쪼개져 조용히 엉뚱해진다."""
    (tmp_path / ".commitlintai.yml").write_text("scopes: auth\n", encoding="utf-8")

    assert load_config(cwd=str(tmp_path)) == Config()


def test_load_config_coerces_non_string_scopes(tmp_path: Path) -> None:
    (tmp_path / ".commitlintai.yml").write_text("scopes: [1, 2]\n", encoding="utf-8")

    assert load_config(cwd=str(tmp_path)).scopes == ("1", "2")
