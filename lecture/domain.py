from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models/ggml-large-v3-turbo-q5_0.bin"
VAD = ROOT / "models/ggml-silero-v6.2.0.bin"


class LectureError(Exception):
    """An actionable error in local input or tool output."""


@dataclass(frozen=True)
class Segment:
    start: int
    end: int
    text: str


def timestamp(ms: int) -> str:
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"
