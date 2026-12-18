"""All formats share the same filtering boundary before writing any bytes."""

import os
import re
import sys
from bisect import bisect_right
from pathlib import Path
from tempfile import TemporaryDirectory

from .domain import LectureError, Segment, timestamp
from .notes import Notes, chunks
from .privacy import MASK, filter_text, scan
from .subtitles import subtitles


def review(rows: list[Segment]) -> None:
    """Require explicit page-by-page approval on a local terminal."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise LectureError("Для просмотра нужен интерактивный терминал.")
    try:
        print("\033[?1049h", end="")
        for offset in range(0, len(rows), 6):
            end = min(offset + 6, len(rows))
            while True:
                print("\033[2J\033[H", end="")
                for index, row in enumerate(rows[offset:end], 1):
                    print(index, timestamp(row.start), row.text)
                print(f"\nФрагменты {offset + 1}–{end} из {len(rows)}.")
                answer = (
                    input("Номер — скрыть, да/y — одобрить, Enter — отменить: ").strip().lower()
                )
                if answer in {"y", "да"}:
                    break
                if answer not in {str(i) for i in range(1, end - offset + 1)}:
                    raise LectureError("Запись отменена.")
                position = offset + int(answer) - 1
                row = rows[position]
                rows[position] = Segment(row.start, row.end, MASK)
    except EOFError:
        raise LectureError("Запись отменена.") from None
    finally:
        print("\033[?1049l", end="", flush=True)


def decide_masks(rows: list[Segment]) -> tuple[list[str], dict[str, str]]:
    """Review merged spans once, including matches crossing subtitle boundaries."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise LectureError("Для проверки скрытий нужен интерактивный терминал.")
    lines, hidden = scan([row.text for row in rows])
    text = "\n".join(lines)
    spans = list(re.finditer(b"\x01+", hidden))
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    # Represent kept occurrences individually until the last privacy pass in Markdown.
    tokens: dict[str, str] = {}
    prefix = "⟦keep"
    while prefix in text:
        prefix += "x"
    pieces = []
    pos = 0
    try:
        print("\033[?1049h", end="")
        for i, span in enumerate(spans, 1):
            a, b = span.span()
            row = rows[bisect_right(starts, a) - 1]
            before = text[max(pos, a - 50) : a]
            limit = spans[i].start() if i < len(spans) else len(text)
            after = text[b : min(limit, b + 50)]
            pieces.append(text[pos:a])
            pos = b
            print("\033[2J\033[H", end="")
            print(f"Совпадение {i} из {len(spans)} · {timestamp(row.start)}")
            print(f"\n{before}【{text[a:b]}】{after}\n")
            while True:
                answer = (
                    input("Скрыть? Enter/y — скрыть, n — сохранить открыто, q — отменить: ")
                    .strip()
                    .lower()
                )
                if answer in {"", "y", "да", "n", "нет"}:
                    break
                if answer in {"q", "отмена"}:
                    raise LectureError("Запись отменена.")
            for j, fragment in enumerate(text[a:b].split("\n")):
                if j:
                    pieces.append("\n")
                if not fragment:
                    continue
                if answer in {"n", "нет"}:
                    token = f"{prefix}{len(tokens):x}⟧"
                    tokens[token] = fragment
                    pieces.append(token)
                else:
                    pieces.append(MASK)
    except EOFError:
        raise LectureError("Запись отменена.") from None
    finally:
        print("\033[2J\033[H\033[?1049l", end="", flush=True)
    pieces.append(text[pos:])
    return "".join(pieces).split("\n"), tokens


def render(rows: list[Segment], notes: Notes | None, privacy: str) -> dict[str, str]:
    if privacy not in {"review", "masks", "auto", "off"}:
        raise LectureError("Неизвестный режим приватности.")
    review_masks = privacy == "masks"
    redact = privacy != "off"
    lines, tokens = decide_masks(rows) if review_masks else ([row.text for row in rows], {})
    clean = filter_text(lines) if redact else lines
    protected = [Segment(row.start, row.end, text) for row, text in zip(rows, clean, strict=True)]

    def restore(text: str) -> str:
        return re.sub(r"⟦keepx*[0-9a-f]+⟧", lambda m: tokens.get(m[0], m[0]), text)

    rows = [Segment(row.start, row.end, restore(row.text)) for row in protected]
    if privacy == "review":
        review(rows)
    files = {
        "lecture.txt": "\n".join(row.text for row in rows) + "\n",
        "lecture.srt": "\n\n".join(
            f"{i}\n{timestamp(s.start)} --> {timestamp(s.end)}\n{s.text}"
            for i, s in enumerate(subtitles(rows), 1)
        )
        + "\n",
    }
    if notes:
        for i, part in enumerate(
            chunks(protected if review_masks else rows, notes, restore, redact=redact), 1
        ):
            files[f"notes-{i:04}.md"] = part
    return files


def publish(target: Path, files: dict[str, str]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with TemporaryDirectory(dir=target.parent) as directory:
        work = Path(directory) / "result"
        work.mkdir(mode=0o700)
        for name, data in files.items():
            fd = os.open(work / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(data)
        if target.exists():
            raise LectureError("Папка результата уже существует.")
        work.rename(target)
