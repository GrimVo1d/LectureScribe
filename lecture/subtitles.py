import re
import textwrap
from collections.abc import Iterator

from .domain import Segment


def subtitles(rows: list[Segment]) -> Iterator[Segment]:
    """Preserve original endpoints and interpolate inside long Whisper segments."""
    for row in rows:
        groups = []
        sentences = (
            re.split(r"(?<=[.!?]) (?=[А-ЯЁA-Z])", row.text) if len(row.text) > 84 else [row.text]
        )
        for sentence in sentences:
            lines = textwrap.wrap(
                sentence, width=42, break_long_words=False, break_on_hyphens=False
            )
            groups.extend("\n".join(lines[i : i + 2]) for i in range(0, len(lines), 2))
        duration = row.end - row.start
        if duration < len(groups):
            yield row
            continue
        start = row.start
        consumed = 0
        for index, group in enumerate(groups, 1):
            consumed += len(group) + 1
            # Reserve at least one millisecond per cue, including the last.
            end = row.start + index + (duration - len(groups)) * consumed // (len(row.text) + 1)
            yield Segment(start, end, group)
            start = end
