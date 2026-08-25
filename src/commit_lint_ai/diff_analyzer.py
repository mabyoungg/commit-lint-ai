from __future__ import annotations

from dataclasses import dataclass

from .git import GitCommandError, run_git

__all__ = [
    "FileChange",
    "GitCommandError",
    "get_staged_diff",
    "get_staged_files",
    "summarize_staged_changes",
]


@dataclass(frozen=True)
class FileChange:
    path: str
    status: str
    insertions: int
    deletions: int


_STATUS_CODES = {
    "A": "added",
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
}


def get_staged_diff(cwd: str | None = None) -> str:
    """`git diff --cached`의 원본 출력을 반환한다."""
    return run_git(["diff", "--cached"], cwd=cwd)


def get_staged_files(cwd: str | None = None) -> list[FileChange]:
    """staged된 변경사항을 파일 단위로 파싱해 반환한다."""
    numstat = run_git(["diff", "--cached", "--numstat"], cwd=cwd)
    name_status = run_git(["diff", "--cached", "--name-status"], cwd=cwd)

    stats: dict[str, tuple[int, int]] = {}
    for line in numstat.splitlines():
        if not line.strip():
            continue
        insertions, deletions, raw_path = line.split("\t", 2)
        path = raw_path.split("\t")[-1]
        stats[path] = (
            0 if insertions == "-" else int(insertions),
            0 if deletions == "-" else int(deletions),
        )

    changes: list[FileChange] = []
    for line in name_status.splitlines():
        if not line.strip():
            continue
        code, *paths = line.split("\t")
        status = _STATUS_CODES.get(code[0], "modified")
        path = paths[-1]
        insertions, deletions = stats.get(path, (0, 0))
        changes.append(
            FileChange(path=path, status=status, insertions=insertions, deletions=deletions)
        )

    return changes


def summarize_staged_changes(cwd: str | None = None) -> str:
    """파일별 변경사항을 한 줄씩 요약한 문자열을 반환한다."""
    changes = get_staged_files(cwd=cwd)
    if not changes:
        return "(staged 변경 없음)"
    return "\n".join(
        f"{c.status}: {c.path} (+{c.insertions}/-{c.deletions})" for c in changes
    )
