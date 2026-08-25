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


def _count(raw: str) -> int:
    """numstat의 증감 수치를 읽는다. 바이너리 파일은 '-'로 표시되므로 0으로 본다."""
    return 0 if raw == "-" else int(raw)


def _parse_numstat(output: str) -> dict[str, tuple[int, int]]:
    """`--numstat -z` 출력을 경로 → (추가, 삭제) 로 파싱한다.

    일반 항목은 `추가\\t삭제\\t경로\\0` 한 덩어리지만, 이름이 바뀐 항목은
    `추가\\t삭제\\t\\0이전경로\\0새경로\\0`처럼 경로가 따로 떨어져 나온다.
    """
    tokens = output.split("\0")
    stats: dict[str, tuple[int, int]] = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue

        fields = token.split("\t")
        if len(fields) < 3:
            continue
        insertions, deletions, path = fields[0], fields[1], fields[2]

        if not path:  # rename/copy: 이전 경로와 새 경로가 뒤따른다
            if index + 1 >= len(tokens):
                break
            path = tokens[index + 1]
            index += 2

        stats[path] = (_count(insertions), _count(deletions))
    return stats


def _parse_name_status(output: str) -> list[tuple[str, str]]:
    """`--name-status -z` 출력을 (상태 코드, 경로) 목록으로 파싱한다.

    rename/copy는 상태 코드 뒤에 이전 경로와 새 경로가 차례로 오며, 이때는 새 경로를
    쓴다.
    """
    tokens = output.split("\0")
    entries: list[tuple[str, str]] = []
    index = 0
    while index < len(tokens):
        code = tokens[index]
        index += 1
        if not code or index >= len(tokens):
            continue

        path = tokens[index]
        index += 1
        if code[0] in ("R", "C"):
            if index >= len(tokens):
                break
            path = tokens[index]
            index += 1

        entries.append((code[0], path))
    return entries


def get_staged_files(cwd: str | None = None) -> list[FileChange]:
    """staged된 변경사항을 파일 단위로 파싱해 반환한다.

    두 명령 모두 `-z`로 실행한다. 기본 출력은 비 ASCII 경로를 따옴표로 감싸고 octal
    escape로 바꿔버려(예: 한글 파일명) 사용자에게도 LLM에게도 읽을 수 없는 경로가
    전달되고, 이름이 바뀐 파일의 경로도 `이전 => 새` 형태로 합쳐져 증감 수치와
    짝지을 수 없다. `-z`는 두 문제를 모두 없앤다.
    """
    stats = _parse_numstat(run_git(["diff", "--cached", "--numstat", "-z"], cwd=cwd))
    entries = _parse_name_status(run_git(["diff", "--cached", "--name-status", "-z"], cwd=cwd))

    changes: list[FileChange] = []
    for code, path in entries:
        insertions, deletions = stats.get(path, (0, 0))
        changes.append(
            FileChange(
                path=path,
                status=_STATUS_CODES.get(code, "modified"),
                insertions=insertions,
                deletions=deletions,
            )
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
