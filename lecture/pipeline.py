import hashlib
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path

from .domain import VAD, LectureError, Segment
from .export import publish, render
from .glossary import Glossary
from .notes import Notes
from .speech import Speech, recognize, segments

MEDIA = frozenset(
    ".mp4 .webm .mov .avi .mkv .m4a .mp3 .aac .ogg .opus .flac .wav .aiff .m4v".split()
)


@dataclass(frozen=True)
class Pipeline:
    model: Path
    track: int
    speech: Speech
    glossary: Glossary
    notes: Notes | None
    privacy: str = "review"

    def transcribe(self, source: Path) -> list[Segment]:
        if source.suffix.lower() == ".json":
            raw = source.read_text(encoding="utf-8")
        else:
            raw = recognize(source, self.model, self.track, self.speech, self.glossary)
        return segments(raw, self.glossary)

    def fingerprint(self) -> bytes:
        # Invalidate completed jobs when processing settings or model bytes change.
        digest = hashlib.sha256(b"lecture-v2")
        digest.update(
            repr(
                (self.speech, self.glossary, self.track, self.notes, self.privacy == "review")
            ).encode()
        )
        if self.privacy == "masks":
            digest.update(b"review-masks")
        elif self.privacy == "off":
            digest.update(b"no-redact")
        for path in [self.model, VAD] if self.speech.vad else [self.model]:
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
        return digest.digest()

    def run(self, source: Path, output: Path | None) -> int:
        batch = source.is_dir()
        if batch:
            items = sorted(
                p
                for p in source.iterdir()
                if p.suffix.lower() in MEDIA
                and not p.name.startswith(".")
                and not p.is_symlink()
                and p.is_file()
            )
        elif source.is_file():
            items = [source]
        else:
            raise LectureError("Файл не найден.")
        if not items:
            print("Нет записей. Поместите лекции в папку input.")
            return 0
        key = self.fingerprint() if batch else b""
        failures = 0
        for index, path in enumerate(items, 1):
            print(f"[{index}/{len(items)}]", flush=True)
            try:
                if batch:
                    with path.open("rb") as stream:
                        identity = hashlib.file_digest(stream, "sha256").digest()
                    name = hashlib.sha256(key + identity).hexdigest()[:24]
                    target = (output or Path("output")) / name
                    if all((target / f).is_file() for f in ("lecture.txt", "lecture.srt")) and (
                        not self.notes or (target / "notes-0001.md").is_file()
                    ):
                        print("Уже обработано.")
                        continue
                else:
                    target = output or Path("output") / secrets.token_hex(12)
                if target.exists():
                    raise LectureError("Папка результата уже существует. Укажите другую через -o.")
                rows = self.transcribe(path)
                publish(target, render(rows, self.notes, self.privacy))
                print("Готово." if output and not batch else f"Готово — {target.name}")
            except (LectureError, OSError, ValueError) as exc:
                failures += 1
                print(
                    str(exc) if isinstance(exc, LectureError) else "Ошибка обработки файла.",
                    file=sys.stderr,
                )
        print(f"Всего {len(items)}, ошибок {failures}.")
        return int(failures > 0)
