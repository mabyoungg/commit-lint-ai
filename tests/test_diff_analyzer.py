from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from commit_lint_ai.diff_analyzer import (
    FileChange,
    GitCommandError,
    get_staged_diff,
    get_staged_files,
    summarize_staged_changes,
)


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    return tmp_path


def test_get_staged_diff_empty_when_nothing_staged(git_repo: Path) -> None:
    assert get_staged_diff(cwd=str(git_repo)) == ""


def test_get_staged_diff_contains_added_line(git_repo: Path) -> None:
    (git_repo / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    diff = get_staged_diff(cwd=str(git_repo))

    assert "+print('hi')" in diff


def test_get_staged_diff_reads_non_ascii_content(git_repo: Path) -> None:
    """git 출력은 UTF-8이다. 인코딩을 지정하지 않으면 Windows에서 로케일 코드페이지
    (예: cp949)로 디코딩하다 한글에서 UnicodeDecodeError로 실패한다."""
    (git_repo / "a.py").write_text("print('안녕하세요')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    diff = get_staged_diff(cwd=str(git_repo))

    assert "안녕하세요" in diff


def test_get_staged_diff_raises_outside_git_repo(tmp_path: Path) -> None:
    with pytest.raises(GitCommandError):
        get_staged_diff(cwd=str(tmp_path))


def test_get_staged_files_detects_added_file(git_repo: Path) -> None:
    (git_repo / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    changes = get_staged_files(cwd=str(git_repo))

    assert changes == [FileChange(path="a.py", status="added", insertions=1, deletions=0)]


def test_get_staged_files_detects_modified_file(git_repo: Path) -> None:
    (git_repo / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=git_repo, check=True)

    (git_repo / "a.py").write_text("print('hi')\nprint('bye')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    changes = get_staged_files(cwd=str(git_repo))

    assert changes == [FileChange(path="a.py", status="modified", insertions=1, deletions=0)]


def test_get_staged_files_detects_deleted_file(git_repo: Path) -> None:
    (git_repo / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=git_repo, check=True)

    (git_repo / "a.py").unlink()
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    changes = get_staged_files(cwd=str(git_repo))

    assert changes == [FileChange(path="a.py", status="deleted", insertions=0, deletions=1)]


def test_get_staged_files_reports_line_counts_for_renamed_file(git_repo: Path) -> None:
    """rename은 numstat 기본 출력에서 경로가 '이전 => 새'로 합쳐져 나와, 증감 수치와
    짝지어지지 않고 +0/-0으로 보고되던 문제를 막는다."""
    source = git_repo / "old.py"
    source.write_text("a\nb\nc\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=git_repo, check=True)

    subprocess.run(["git", "mv", "old.py", "new.py"], cwd=git_repo, check=True)
    (git_repo / "new.py").write_text("a\nb\nc\nd\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=git_repo, check=True)

    changes = get_staged_files(cwd=str(git_repo))

    assert changes == [FileChange(path="new.py", status="renamed", insertions=1, deletions=0)]


def test_get_staged_files_keeps_non_ascii_path_readable(git_repo: Path) -> None:
    """기본 출력은 한글 경로를 따옴표 + octal escape로 바꿔버려, 사용자에게도 LLM에게도
    읽을 수 없는 경로가 전달된다."""
    (git_repo / "한글 파일.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=git_repo, check=True)

    changes = get_staged_files(cwd=str(git_repo))

    assert changes == [
        FileChange(path="한글 파일.py", status="added", insertions=1, deletions=0)
    ]


def test_get_staged_files_handles_multiple_files(git_repo: Path) -> None:
    (git_repo / "a.py").write_text("one\n", encoding="utf-8")
    (git_repo / "b.py").write_text("two\nthree\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=git_repo, check=True)

    changes = get_staged_files(cwd=str(git_repo))

    assert changes == [
        FileChange(path="a.py", status="added", insertions=1, deletions=0),
        FileChange(path="b.py", status="added", insertions=2, deletions=0),
    ]


def test_get_staged_files_empty_when_nothing_staged(git_repo: Path) -> None:
    assert get_staged_files(cwd=str(git_repo)) == []


def test_summarize_staged_changes_no_changes(git_repo: Path) -> None:
    assert summarize_staged_changes(cwd=str(git_repo)) == "(staged 변경 없음)"


def test_summarize_staged_changes_lists_file(git_repo: Path) -> None:
    (git_repo / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    assert summary == "added: a.py (+1/-0)"
