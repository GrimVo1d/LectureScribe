"""Offline transcription on macOS or in Docker."""

import argparse
import sys
import tomllib
from pathlib import Path

from lecture.domain import MODEL, ROOT, LectureError
from lecture.glossary import Glossary
from lecture.notes import Notes
from lecture.pipeline import Pipeline
from lecture.speech import Speech


def choose_privacy() -> str:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return "review"
    print("Приватность для всей очереди")
    print("1. Скрыть совпадения и проверить весь текст (Enter)")
    print("2. Проверить только предложенные скрытия")
    print("3. Скрыть автоматически и сохранить без просмотра")
    print("4. Сохранить без скрытия, включая личные данные")
    options = {"": "review", "1": "review", "2": "masks", "3": "auto", "4": "off"}
    try:
        while True:
            answer = input("Выберите 1–4 или q для отмены: ").strip().lower()
            if answer in options:
                return options[answer]
            if answer == "q":
                raise LectureError("Запуск отменён.")
    except EOFError:
        raise LectureError("Запуск отменён.") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Transcribe lectures locally")
    parser.add_argument(
        "source", type=Path, nargs="?", default=Path("input"), help="Input file or directory"
    )
    parser.add_argument("-o", "--output", type=Path, help="Output directory")
    parser.add_argument("--model", type=Path, default=MODEL, help="GGML model file")
    parser.add_argument("--language", help="Spoken language, e.g. ru, en or auto")
    parser.add_argument("--track", type=int, default=0, help="Audio track index, starting at zero")
    parser.add_argument("--no-vad", action="store_true", help="Disable Silero VAD")
    parser.add_argument("--no-notes", action="store_true", help="Export TXT and SRT only")
    speed = parser.add_mutually_exclusive_group()
    for flag, count, help_text in (
        ("--eco", 2, "2 threads with lower CPU priority"),
        ("--balanced", 4, "4 threads (default)"),
        ("--performance", 8, "8 threads"),
    ):
        speed.add_argument(flag, dest="threads", action="store_const", const=count, help=help_text)
    parser.set_defaults(threads=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--review",
        dest="privacy",
        action="store_const",
        const="review",
        help="Review the full transcript before saving (default)",
    )
    mode.add_argument(
        "--review-masks",
        dest="privacy",
        action="store_const",
        const="masks",
        help="Review proposed redactions only",
    )
    mode.add_argument(
        "--auto",
        dest="privacy",
        action="store_const",
        const="auto",
        help="Redact automatically without manual review",
    )
    mode.add_argument(
        "--no-redact",
        dest="privacy",
        action="store_const",
        const="off",
        help="Save without redacting personal information",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--glossary", type=Path, default=ROOT / "config" / "terms.toml", help="TOML glossary file"
    )
    group.add_argument(
        "--no-glossary", action="store_true", help="Disable glossary hints and replacements"
    )
    args = parser.parse_args(argv)
    if args.track < 0:
        parser.error("--track должен быть неотрицательным")
    try:
        with (ROOT / "config" / "settings.toml").open("rb") as stream:
            settings = tomllib.load(stream)
        speech = settings["speech"]
        speech["threads"] = args.threads
        if args.language:
            speech["language"] = args.language
        if args.no_vad:
            speech["vad"] = False
        glossary = Glossary((), {}) if args.no_glossary else Glossary.load(args.glossary)
        privacy = args.privacy or choose_privacy()
        if privacy == "off":
            print("Внимание! Личные данные могут сохраниться во всех файлах.", file=sys.stderr)
        pipeline = Pipeline(
            args.model,
            args.track,
            Speech(**speech),
            glossary,
            None if args.no_notes else Notes(**settings["notes"]),
            privacy,
        )
        return pipeline.run(args.source, args.output)
    except (OSError, ValueError, TypeError, KeyError):
        print("Проверьте настройки, модели и доступ к файлам.", file=sys.stderr)
        return 1
    except LectureError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Прервано.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
