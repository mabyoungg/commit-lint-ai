"""staged된 변경을 LLM에게 넘길 요약으로 바꾼다.

파일별 상태·증감 수치에 더해 실제로 바뀐 줄을 발췌해 담는다. 경로와 숫자만으로는
모델이 무엇이 바뀌었는지 알 수 없어 제안이 뻔한 문장으로 수렴하기 때문이다. 대신
diff가 크면 프롬프트가 모델의 컨텍스트를 넘기므로 여러 겹의 상한을 둔다.
"""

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

# LLM 프롬프트에 담을 diff 발췌의 전체 상한. 파일이 수십 개인 커밋에서도 프롬프트가
# 모델의 컨텍스트를 넘지 않도록 하는 예산이다. 넘치면 파일마다 몫을 나눠 잘라내되,
# 앞 파일이 덜 쓴 몫은 뒤 파일이 이어받는다.
MAX_SUMMARY_CHARS = 4000

# 파일 수가 아주 많아도 파일당 이 정도는 보여준다. 균등 분배만 하면 파일 50개짜리
# 커밋에서 파일당 80자가 되어 아무 정보도 남지 않기 때문이다.
MIN_FILE_BUDGET_CHARS = 200

# 파일 헤더는 발췌 예산과 별개로 쌓이므로, 파일 수 자체에도 상한이 필요하다. 수백 개짜리
# 커밋에서 모든 경로를 나열해 봐야 헤더만으로 프롬프트가 커질 뿐이다.
MAX_FILES_LISTED = 50

# 압축된 자바스크립트처럼 한 줄이 수천 자인 파일이 예산을 통째로 먹는 것을 막는다.
MAX_LINE_CHARS = 160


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
    """`git diff --cached`의 원본 출력을 반환한다.

    `core.quotePath=false`로 실행해야 비 ASCII 경로가 octal escape로 깨지지 않는다.
    """
    return run_git(["-c", "core.quotePath=false", "diff", "--cached"], cwd=cwd)


def _count(raw: str) -> int:
    """numstat의 증감 수치를 읽는다. 바이너리 파일은 '-'로 표시되므로 0으로 본다."""
    return 0 if raw == "-" else int(raw)


def _parse_numstat(output: str) -> dict[str, tuple[int, int]]:
    """`--numstat -z` 출력을 경로 → (추가, 삭제) 로 파싱한다.

    일반 항목은 `추가\t삭제\t경로\0` 한 덩어리지만, 이름이 바뀐 항목은
    `추가\t삭제\t\0이전경로\0새경로\0`처럼 경로가 따로 떨어져 나온다.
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


def _unquote_path(raw: str) -> str:
    """diff 헤더의 경로를 원래 문자열로 되돌린다.

    `core.quotePath=false`를 써도 따옴표나 제어문자가 들어간 경로는 여전히 C 스타일로
    인용된다. 경로 뒤에 붙는 탭(공백이 포함된 경로에서 git이 덧붙인다)도 함께 떼어낸다.
    """
    path = raw.rstrip("\t")
    if not (path.startswith('"') and path.endswith('"') and len(path) >= 2):
        return path
    try:
        return path[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return path[1:-1]


def _shorten(line: str) -> str:
    return line if len(line) <= MAX_LINE_CHARS else line[: MAX_LINE_CHARS - 1] + "…"


def _split_diff_by_file(diff_text: str) -> dict[str, tuple[str, ...]]:
    """원본 diff를 경로 → 발췌 줄 목록으로 나눈다.

    발췌에는 실제로 바뀐 줄(`+`/`-`)과, 함수 문맥이 붙어 있는 경우의 hunk 헤더만
    담는다. 문맥 없는 줄 번호(`@@ -1,5 +1,7 @@`)는 LLM에게 아무 정보도 주지 않으므로
    버린다. 바이너리 파일은 `+`/`-` 줄이 아예 없어 자연히 빈 목록이 된다.
    """
    bodies: dict[str, tuple[str, ...]] = {}
    path: str | None = None
    body: list[str] = []

    def flush() -> None:
        if path is not None:
            bodies[path] = tuple(body)

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            flush()
            path, body = None, []
        elif line.startswith("+++ "):
            target = line[4:]
            # 삭제된 파일은 `+++ /dev/null`이라 `--- a/경로` 쪽에서 이미 잡아둔다.
            if target != "/dev/null":
                path = _unquote_path(target).removeprefix("b/")
        elif line.startswith("--- "):
            source = line[4:]
            if source != "/dev/null":
                path = _unquote_path(source).removeprefix("a/")
        elif line.startswith("@@"):
            _, _, context = line.partition("@@ ")[2].partition("@@")
            context = context.strip()
            if context:
                body.append(f"@@ {_shorten(context)}")
        elif line.startswith(("+", "-")) and not line.startswith(("+++", "---")):
            body.append(_shorten(line))

    flush()
    return bodies


def _fit_body(body: tuple[str, ...], budget: int) -> tuple[list[str], int]:
    """예산 안에 들어가는 만큼만 남기고, 잘려나간 줄 수를 함께 반환한다."""
    kept: list[str] = []
    used = 0
    for line in body:
        cost = len(line) + 3  # 들여쓰기 두 칸 + 줄바꿈
        if used + cost > budget:
            break
        kept.append(line)
        used += cost
    return kept, len(body) - len(kept)


def _render_summary(
    changes: list[FileChange],
    bodies: dict[str, tuple[str, ...]],
    *,
    budget: int = MAX_SUMMARY_CHARS,
) -> str:
    """파일별 헤더와 diff 발췌를 예산 안에서 조립한다.

    예산은 파일 수로 나눠 배분하되, 앞선 파일이 덜 쓴 몫은 뒤 파일이 이어받는다.
    파일이 아주 많으면 목록 자체도 잘라내고 몇 개가 생략됐는지 알린다.
    """
    lines: list[str] = []
    remaining = budget
    listed = changes[:MAX_FILES_LISTED]

    for index, change in enumerate(listed):
        header = f"{change.status}: {change.path} (+{change.insertions}/-{change.deletions})"
        lines.append(header)
        remaining -= len(header) + 1

        body = bodies.get(change.path, ())
        if not body or remaining <= 0:
            continue

        files_left = len(listed) - index
        share = min(remaining, max(MIN_FILE_BUDGET_CHARS, remaining // files_left))
        kept, dropped = _fit_body(body, share)
        for line in kept:
            lines.append(f"  {line}")
            remaining -= len(line) + 3
        if dropped:
            note = f"  … ({dropped}줄 더)"
            lines.append(note)
            remaining -= len(note) + 1

    hidden = len(changes) - len(listed)
    if hidden:
        lines.append(f"… ({hidden}개 파일 더)")

    return "\n".join(lines)


def summarize_staged_changes(cwd: str | None = None) -> str:
    """파일별 변경사항과 실제로 바뀐 줄의 발췌를 요약해 반환한다.

    경로와 증감 수치만으로는 LLM이 무엇이 바뀌었는지 알 수 없어 제안이 뻔한 문장으로
    수렴한다. 그래서 바뀐 줄 자체를 함께 넘긴다. 발췌를 뽑는 데 실패하더라도 예외를
    던지지 않고 기존의 경로+증감 요약으로 물러난다 (F6, fail-open).
    """
    changes = get_staged_files(cwd=cwd)
    if not changes:
        return "(staged 변경 없음)"

    try:
        bodies = _split_diff_by_file(get_staged_diff(cwd=cwd))
    except GitCommandError:
        bodies = {}

    return _render_summary(changes, bodies)
