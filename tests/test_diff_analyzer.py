from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from commit_lint_ai import diff_analyzer
from commit_lint_ai.diff_analyzer import (
    MAX_FILES_LISTED,
    MAX_SUMMARY_CHARS,
    FileChange,
    GitCommandError,
    get_staged_diff,
    get_staged_files,
    summarize_staged_changes,
)

LF = chr(10)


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

    assert changes == [FileChange(path="한글 파일.py", status="added", insertions=1, deletions=0)]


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


def test_summarize_staged_changes_lists_file_with_changed_lines(git_repo: Path) -> None:
    """경로와 증감 수치만으로는 LLM이 무엇이 바뀌었는지 알 수 없다. 바뀐 줄도 넘겨야 한다."""
    (git_repo / "a.py").write_text("print(1)" + LF, encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    assert summary.splitlines() == [
        "added: a.py (+1/-0)",
        "  +print(1)",
    ]


def _commit_initial(git_repo: Path, name: str, body: str) -> None:
    (git_repo / name).write_text(body, encoding="utf-8")
    subprocess.run(["git", "add", name], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=git_repo, check=True)


def test_summarize_includes_function_context_from_hunk_header(git_repo: Path) -> None:
    """어떤 함수가 바뀌었는지가 제안 품질을 가르므로 hunk의 함수 문맥을 넘긴다."""
    body = [
        "def login(user):",
        "    return ok",
        "",
        "",
        "def logout(user):",
        "    a = 1",
        "    b = 2",
        "    c = 3",
        "    d = 4",
        "    return bye",
        "",
    ]
    original = LF.join(body)
    _commit_initial(git_repo, "auth.py", original)
    changed = original.replace("    return bye", "    audit(user)" + LF + "    return bye")
    (git_repo / "auth.py").write_text(changed, encoding="utf-8")
    subprocess.run(["git", "add", "auth.py"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    assert "@@ def logout(user):" in summary
    assert "  +    audit(user)" in summary


def test_summarize_omits_content_for_binary_files(git_repo: Path) -> None:
    (git_repo / "blob.bin").write_bytes(bytes(range(256)))
    subprocess.run(["git", "add", "blob.bin"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    assert summary.splitlines() == ["added: blob.bin (+0/-0)"]


def test_summarize_keeps_non_ascii_paths_and_lines_readable(git_repo: Path) -> None:
    """octal escape로 깨진 경로나 내용이 LLM에게 전달되면 아무 의미가 없다."""
    (git_repo / "한글 파일.py").write_text("# 로그인 처리" + LF, encoding="utf-8")
    subprocess.run(["git", "add", "한글 파일.py"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    assert "added: 한글 파일.py (+1/-0)" in summary
    assert "  +# 로그인 처리" in summary
    assert chr(92) not in summary


def test_summarize_shortens_very_long_lines(git_repo: Path) -> None:
    """압축된 파일의 한 줄이 예산을 통째로 먹어서는 안 된다."""
    (git_repo / "bundle.js").write_text("x" * 5000 + LF, encoding="utf-8")
    subprocess.run(["git", "add", "bundle.js"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    excerpt = summary.splitlines()[1]
    assert len(excerpt) < 200
    assert excerpt.endswith("…")


def test_summarize_stays_within_budget_for_large_commits(git_repo: Path) -> None:
    """파일이 많아도 프롬프트가 모델의 컨텍스트를 넘지 않아야 한다."""
    for index in range(40):
        name = f"file_{index:02d}.py"
        (git_repo / name).write_text(
            LF.join(f"line {n} of {name}" for n in range(200)), encoding="utf-8"
        )
    subprocess.run(["git", "add", "-A"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    assert len(summary) <= MAX_SUMMARY_CHARS * 2  # 헤더 40줄은 예산 밖이라 여유를 둔다
    assert "줄 더)" in summary  # 잘려나갔다는 사실을 감춰서는 안 된다
    for index in range(40):
        assert f"file_{index:02d}.py" in summary  # 파일 목록 자체는 온전해야 한다


def test_summarize_falls_back_to_headers_when_diff_unavailable(
    git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """발췌를 못 뽑아도 커밋을 막지 않고 기존 요약으로 물러난다 (F6)."""
    (git_repo / "a.py").write_text("print(1)" + LF, encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=git_repo, check=True)

    def raise_git_error(**_kwargs):
        raise GitCommandError("diff failed")

    monkeypatch.setattr(diff_analyzer, "get_staged_diff", raise_git_error)

    assert summarize_staged_changes(cwd=str(git_repo)) == "added: a.py (+1/-0)"


def test_summarize_caps_the_file_list_for_huge_commits(git_repo: Path) -> None:
    """파일 헤더는 발췌 예산과 별개로 쌓이므로 목록 자체에도 상한이 필요하다."""
    total = MAX_FILES_LISTED + 12
    for index in range(total):
        (git_repo / f"file_{index:03d}.py").write_text("print(1)" + LF, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=git_repo, check=True)

    summary = summarize_staged_changes(cwd=str(git_repo))

    assert summary.count("added: ") == MAX_FILES_LISTED
    assert f"… ({total - MAX_FILES_LISTED}개 파일 더)" in summary
