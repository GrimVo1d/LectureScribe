import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .domain import VAD, LectureError, Segment
from .glossary import Glossary
from .progress import Progress, collect


@dataclass(frozen=True)
class Speech:
    language: str
    vad: bool
    threshold: float
    silence_ms: int
    padding_ms: int
    # Scheduling only. Preserve the existing batch fingerprint across profiles.
    threads: int = field(default=4, repr=False)

    def __post_init__(self) -> None:
        if not (
            0 < self.threshold < 1 and 0 < self.silence_ms <= 5000 and 0 <= self.padding_ms <= 2000
        ):
            raise LectureError("Проверьте параметры VAD.")


def segments(raw: str | list[dict], glossary: Glossary) -> list[Segment]:
    result = []
    try:
        rows = json.loads(raw)["transcription"] if isinstance(raw, str) else raw
        if not isinstance(rows, list):
            raise TypeError
        for row in rows:
            start, end = row["offsets"]["from"], row["offsets"]["to"]
            if type(start) is not int or type(end) is not int or not isinstance(row["text"], str):
                raise TypeError
            if start < 0 or end < start or (result and start < result[-1].start):
                raise LectureError("Некорректная последовательность таймкодов.")
            text = " ".join(row["text"].split())
            if text:
                result.append(Segment(start, max(start + 1, end), glossary.normalize(text)))
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise LectureError("Ожидается JSON whisper-cli с transcription и offsets.") from exc
    if not result:
        raise LectureError("Whisper не распознал речь. Проверьте аудиодорожку.")
    return result


def recognize(
    source: Path, model: Path, track: int, speech: Speech, glossary: Glossary
) -> list[dict]:
    if not model.is_file():
        raise LectureError("Модель не найдена. Запустите sh scripts/download-model.sh или задайте --model.")
    threads = str(speech.threads)
    priority = ["nice", "-n", "15"] if speech.threads == 2 else []
    decoder = [
        *priority,
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-threads",
        threads,
        "-filter_threads",
        threads,
        "-protocol_whitelist",
        "file",
        "-i",
        str(source.resolve()),
        "-map",
        f"0:a:{track}",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        "-f",
        "wav",
        "-",
    ]
    command = [
        *priority,
        "whisper-cli",
        "--threads",
        threads,
        "-m",
        str(model.resolve()),
        "-f",
        "-",
        "-l",
        speech.language,
        # JSON on stdout disables progress. Stream timestamped cues without file output.
        "-pp",
        "-of",
        "unused",
        "-sns",
    ]
    if prompt := glossary.prompt(speech.language):
        command.extend(["--prompt", prompt, "--carry-initial-prompt"])
    metal = sys.platform == "darwin"
    if not metal:
        command.append("--no-gpu")
    command.extend(["--beam-size", "5"])
    if speech.vad:
        if not VAD.is_file():
            raise LectureError("Нет локальной модели Silero VAD.")
        command.extend(
            [
                "--vad",
                "-vm",
                str(VAD),
                "-vt",
                str(speech.threshold),
                "-vsd",
                str(speech.silence_ms),
                "-vp",
                str(speech.padding_ms),
            ]
        )
    print(f"Распознаю речь… Потоков Whisper — {threads}", file=sys.stderr)
    search = "/usr/local/bin:/usr/bin:/bin"
    if metal:
        search = "/opt/homebrew/bin:" + search
    env = {"PATH": search, "HOME": "/tmp", "LANG": "C.UTF-8"}
    env.update(OMP_NUM_THREADS=threads, VECLIB_MAXIMUM_THREADS=threads)
    with subprocess.Popen(
        decoder,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
    ) as ffmpeg:
        assert ffmpeg.stdout is not None
        progress = Progress()
        try:
            with (
                ffmpeg.stdout,
                subprocess.Popen(
                    command,
                    stdin=ffmpeg.stdout,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                ) as whisper,
            ):
                ffmpeg.stdout.close()
                try:
                    rows = collect(whisper, progress)
                except BaseException:
                    whisper.kill()
                    raise
            decoder_status = ffmpeg.wait()
            if whisper.returncode:
                raise LectureError("Ошибка Whisper. Проверьте модель и доступную память.")
            if decoder_status:
                raise LectureError("Ошибка FFmpeg. Проверьте формат и номер дорожки.")
            if metal and not progress.metal:
                raise LectureError(
                    "Не удалось подтвердить Metal. Проверьте whisper.cpp или выберите Docker."
                )
            if not rows:
                raise LectureError("Whisper не распознал речь. Проверьте аудиодорожку.")
        except BaseException:
            if progress.tty:
                print(file=sys.stderr)
            raise
        progress.draw(done=True)
        print("Whisper · Metal" if metal else "Whisper · CPU", file=sys.stderr)
        return rows
