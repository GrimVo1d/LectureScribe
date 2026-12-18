"""Terminal feedback for whisper-cli. Never print child output."""

import os
import re
import selectors
import shutil
import subprocess
import sys
from time import monotonic

from .domain import LectureError, timestamp

_PERCENT = re.compile(rb"whisper_print_progress_callback: progress =\s*(\d+)%")
_DURATION = re.compile(rb"main: processing .*?\(\d+ samples, ([\d.]+) sec\)")
_CUE = re.compile(r"^\[(\d+:\d\d:\d\d\.\d{3}) --> (\d+:\d\d:\d\d\.\d{3})\]\s*(.*)$")


def milliseconds(value: str) -> int:
    hours, minutes, rest = value.split(":")
    seconds, fraction = rest.split(".")
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction)


def clock(seconds: float) -> str:
    return timestamp(round(seconds) * 1000)[:-4]


class Progress:
    def __init__(self) -> None:
        self.start = monotonic()
        self.phase_start = self.start
        self.elapsed_at_update = 0.0
        self.percent = 0.0
        self.duration = 0.0
        self.phase = "Подготовка"
        self.metal = False
        self.last_draw = -1.0
        self.last_percent = -10
        self.tty = sys.stderr.isatty()

    def consume(self, line: bytes) -> None:
        if b"ggml_metal_init:" in line:
            self.metal = True
        if duration := _DURATION.match(line):
            self.duration = float(duration[1])
            self.phase_start = monotonic()
            self.phase = "Речь"
        if line.startswith(b"whisper_vad: total duration"):
            self.phase_start = monotonic()
        if not self.duration and (match := _PERCENT.match(line)):
            # Some builds round past 100. Reserve completion for successful exit.
            self.update(int(match[1]))

    def update(self, percent: float) -> None:
        if percent > self.percent:
            self.percent = min(99.9, percent)
            self.elapsed_at_update = monotonic() - self.phase_start

    def draw(self, done: bool = False) -> None:
        now = monotonic()
        if not done:
            if self.tty and now - self.last_draw < 0.5:
                return
            if not self.tty and self.percent < self.last_percent + 10:
                return
        self.last_draw = now
        self.last_percent = self.percent
        percent = 100 if done else self.percent
        remaining = "оценка…"
        if done:
            remaining = "готово"
        elif percent:
            eta = self.elapsed_at_update * 100 / percent - (now - self.phase_start)
            remaining = f"осталось ≈ {clock(eta)}" if eta >= 1 else "уточняю…"
        width = max(5, min(24, shutil.get_terminal_size().columns - 55))
        count = int(percent * width // 100)
        bar = "█" * count + "░" * (width - count)
        label = f"{self.phase} [{bar}] {int(percent):3d}% · прошло {clock(now - self.start)} · {remaining}"
        print(
            ("\r\033[K" if self.tty else "") + label,
            file=sys.stderr,
            end="" if self.tty and not done else "\n",
            flush=True,
        )


def collect(process: subprocess.Popen[bytes], progress: Progress) -> list[dict]:
    """Drain both pipes concurrently, even while the model is loading."""
    assert process.stdout is not None and process.stderr is not None
    rows = []
    progress.draw()
    with selectors.DefaultSelector() as selector:
        for stream in (process.stdout, process.stderr):
            selector.register(stream, selectors.EVENT_READ, bytearray())
        while selector.get_map():
            for key, _ in selector.select(timeout=0.5):
                data = os.read(key.fd, 65536)
                if not data:
                    selector.unregister(key.fd)
                buffer = key.data
                buffer.extend(data or b"\n")
                *lines, tail = buffer.split(b"\n")
                buffer[:] = tail
                for line in lines:
                    if key.fileobj is process.stderr:
                        progress.consume(bytes(line))
                    elif line.strip():
                        match = _CUE.match(line.decode("utf-8"))
                        if not match:
                            raise LectureError("Неизвестный формат таймкодов Whisper.")
                        start, end, text = match.groups()
                        end_ms = milliseconds(end)
                        if progress.duration:
                            progress.update(end_ms / (10 * progress.duration))
                        rows.append(
                            {"offsets": {"from": milliseconds(start), "to": end_ms}, "text": text}
                        )
            progress.draw()
    return rows
