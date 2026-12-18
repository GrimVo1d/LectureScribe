"""Produce short, timestamped reading sections without calling an LLM."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .domain import LectureError, Segment, timestamp
from .privacy import filter_text


@dataclass(frozen=True)
class Notes:
    chunk_bytes: int
    chapter_minutes: int

    def __post_init__(self) -> None:
        if not 256 <= self.chunk_bytes <= 1_000_000 or not 1 <= self.chapter_minutes <= 120:
            raise LectureError("Проверьте размер частей и продолжительность глав.")


def paragraphs(rows: list[Segment], settings: Notes) -> Iterator[str]:
    chapter_start = -1
    last_end = 0
    current: list[str] = []
    previous = ""
    for row in rows:
        line = re.sub(
            r"(?i)(?<!\w)(?:э{2,}|э(?:-э)+|м(?:-м)+|эм+|uh+|um+)(?!\w)[, ]*", "", row.text
        )
        line = re.sub(r"(?i)\b(\w{3,})(?:\s+\1\b)+", r"\1", line).strip()
        if not line or (line == previous and row.start - last_end < 1500):
            continue
        new_section = (
            chapter_start < 0
            or row.start - last_end >= 15000
            or row.start - chapter_start >= settings.chapter_minutes * 60000
            or re.match(r"(?i)^(?:следующая тема|перейдём к|перейдем к|подведём итоги)\b", line)
        )
        if current and (new_section or row.start - last_end >= 2000 or len(current) >= 5):
            yield " ".join(current)
            current = []
        if new_section:
            chapter_start = row.start
            yield f"## {timestamp(row.start)[:-4]}"
        current.append(line)
        previous = line
        last_end = row.end
    if current:
        yield " ".join(current)


def chunks(
    rows: list[Segment],
    settings: Notes,
    restore: Callable[[str], str] = str,
    *,
    redact: bool = True,
) -> Iterator[str]:
    # UTF-8 byte count is a conservative upper bound for byte-level BPE.
    # Never split a Unicode code point or a redaction marker.
    block = ""
    sections = list(paragraphs(rows, settings))
    for paragraph in filter_text(sections) if redact else sections:
        for i, word in enumerate(restore(paragraph).split()):
            sep = "\n\n" if i == 0 else " "
            if len(word.encode()) + 1 > settings.chunk_bytes:
                raise LectureError("Слишком длинное слово. Увеличьте chunk_bytes.")
            if len((block + sep + word + "\n").encode()) > settings.chunk_bytes and block:
                yield block + "\n"
                block = ""
            block += (sep if block else "") + word
    if block:
        yield block + "\n"
