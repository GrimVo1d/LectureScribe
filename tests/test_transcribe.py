import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lecture.domain import ROOT, LectureError, Segment, timestamp
from lecture.export import render
from lecture.glossary import Glossary
from lecture.notes import Notes, chunks
from lecture.privacy import filter_text, redact
from lecture.speech import segments
from lecture.subtitles import subtitles
from transcribe import main


class LectureTests(unittest.TestCase):
    def setUp(self):
        self.glossary = Glossary.load(ROOT / "config" / "terms.toml")
        self.raw = json.dumps(
            {
                "transcription": [
                    {"offsets": {"from": 1500, "to": 3020}, "text": "  Докер и GitHub. "},
                    {"offsets": {"from": 3500, "to": 5000}, "text": "  REST API."},
                ]
            },
            ensure_ascii=False,
        )

    def test_subtitles(self):
        row = Segment(130, 12300, "Тест Docker и Python. " * 10 + "Конец.")
        cues = list(subtitles([row]))
        self.assertGreater(len(cues), 1)
        self.assertEqual((cues[0].start, cues[-1].end), (row.start, row.end))
        self.assertTrue(all(a.end == b.start for a, b in zip(cues, cues[1:], strict=False)))
        self.assertEqual(" ".join(c.text.replace("\n", " ") for c in cues), row.text)

    def test_terms(self):
        self.assertEqual(
            self.glossary.normalize("джава скрипт, nodejs и ГИТХАБ!"),
            "JavaScript, Node.js и GitHub!",
        )
        self.assertEqual(
            self.glossary.normalize("докера my_api NoSQL APIv2"), "докера my_api NoSQL APIv2"
        )
        self.assertIn("TypeScript", self.glossary.prompt("ru"))

    def test_privacy(self):
        for value in (
            "Иван Петров",
            "пример@example.org",
            "@demo_user",
            "https://example.org/profile",
            "1234 567890",
            "Меня зовут Саша",
        ):
            self.assertEqual(redact([value]), ["[скрыто]"])
        self.assertEqual(
            redact(["+7 (000)", "000-00-00", "Сегодня Docker и Python."]),
            ["[скрыто]", "[скрыто]", "Сегодня Docker и Python."],
        )
        self.assertEqual(redact(["test@", "example.org"]), ["[скрыто]", "[скрыто]"])

    def test_hours(self):
        self.assertEqual(timestamp(3661002), "01:01:01,002")

    def test_invalid_output(self):
        for raw in ("null", "{}", '{"transcription":[]}', self.raw.replace("3020", "100")):
            with self.subTest(raw=raw), self.assertRaises(LectureError):
                segments(raw, self.glossary)


class FileTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.raw = json.dumps(
            {
                "transcription": [
                    {
                        "offsets": {"from": 1500, "to": 3020},
                        "text": "Докер и GitHub. test@example.org",
                    }
                ]
            },
            ensure_ascii=False,
        )

    def test_ambiguous_alias(self):
        path = self.root / "bad.toml"
        path.write_text('[terms]\nA=["test"]\nB=["TEST"]')
        with self.assertRaises(LectureError):
            Glossary.load(path)

    @patch("lecture.pipeline.recognize")
    def test_reexport_offline(self, tool):
        source = self.root / "input.json"
        source.write_text(self.raw)
        target = self.root / "export"
        args = [str(source), "--auto", "--no-notes", "-o", str(target)]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args + ["--no-glossary"]), 1)
        tool.assert_not_called()
        self.assertEqual({f.name for f in target.iterdir()}, {"lecture.txt", "lecture.srt"})
        for path in target.iterdir():
            self.assertNotIn("example.org", path.read_text())
            self.assertIn("[скрыто]", path.read_text())
        self.assertIn("Docker", (target / "lecture.txt").read_text())
        self.assertIn("00:00:01,500 --> 00:00:03,020", (target / "lecture.srt").read_text())

    @patch("lecture.pipeline.recognize", side_effect=LectureError("failure"))
    def test_failure_leaves_no_partial_result(self, tool):
        source = self.root / "lecture 1.mp4"
        source.touch()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(
                main([str(source), "--model", str(source), "-o", str(self.root / "out")]), 1
            )
        self.assertEqual(list(self.root.iterdir()), [source])
        self.assertEqual(source, tool.call_args.args[0])

    def test_batch(self):
        source = self.root / "in"
        source.mkdir()
        for name in ("private1.mp4", "private2.webm"):
            (source / name).write_bytes(b"synthetic")
        model = self.root / "model"
        model.touch()
        output = self.root / "out"
        console = io.StringIO()
        with (
            patch("lecture.pipeline.recognize", return_value=self.raw) as tool,
            redirect_stdout(console),
            redirect_stderr(console),
        ):
            args = [str(source), "-o", str(output), "--model", str(model), "--no-vad", "--auto"]
            self.assertEqual(main(args), 0)
            self.assertEqual(main(args), 0)
            self.assertEqual(tool.call_count, 1)
        self.assertNotIn("private", console.getvalue())
        (folder,) = output.iterdir()
        self.assertNotIn("private", folder.name)
        self.assertIn("notes-0001.md", {p.name for p in folder.iterdir()})
        for p in folder.iterdir():
            self.assertNotIn("example.org", p.read_text())

    def test_secrets(self):
        for line in (
            "postgres://user:demo@localhost/db",
            "Bearer sample",
            "ghp_abcdefghijk",
            "api_key = sample",
            "код из смс 0000",
            "test\u200b@example.org",
        ):
            self.assertEqual(filter_text([line]), ["[скрыто]"])

    def test_notes(self):
        rows = [
            Segment(i * 5000, i * 5000 + 1000, f"Э-э, Python Python и Docker {i}.")
            for i in range(50)
        ]
        result = list(chunks(rows, Notes(256, 1)))
        self.assertGreater(len(result), 1)
        self.assertTrue(all(len(part.encode()) <= 256 for part in result))
        self.assertNotIn("Э-э", "".join(result))
        self.assertEqual("".join(result).count("Python"), 50)

    def test_manual_mask_all_formats(self):
        rows = [Segment(0, 2000, "фрагмент"), Segment(2000, 4000, "Docker")]
        with (
            redirect_stdout(io.StringIO()),
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", side_effect=["1", "да"]),
        ):
            files = render(rows, Notes(500, 1), "review")
        for data in files.values():
            self.assertNotIn("фрагмент", data)
            self.assertIn("[скрыто]", data)
            self.assertIn("Docker", data)

    def test_mask_decisions(self):
        rows = [
            Segment(0, 1000, "Docker Compose и test@"),
            Segment(1000, 2000, "example.org, затем Docker Compose."),
        ]
        with (
            redirect_stdout(io.StringIO()),
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", side_effect=["n", "", "y"]) as ask,
        ):
            files = render(rows, Notes(500, 1), "masks")
        self.assertEqual(ask.call_count, 3)
        for data in files.values():
            self.assertEqual(data.count("Docker Compose"), 1)
            self.assertNotIn("test@", data)
            self.assertNotIn("example.org", data)
            self.assertNotIn("⟦keep", data)
            self.assertIn("[скрыто]", data)

    @patch("lecture.pipeline.Pipeline.run", autospec=True, return_value=0)
    def test_profiles_and_mask_review(self, run):
        for args, threads in [([], 4), (["--eco"], 2), (["--balanced"], 4), (["--performance"], 8)]:
            with self.subTest(args=args):
                self.assertEqual(main(["input", "--review-masks", *args]), 0)
                pipeline = run.call_args.args[0]
                self.assertEqual(pipeline.speech.threads, threads)
                self.assertEqual(pipeline.privacy, "masks")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["--eco", "--performance"])

    def test_mask_abort(self):
        source = self.root / "input.json"
        source.write_text(self.raw)
        target = self.root / "out"
        with (
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", return_value="q"),
        ):
            self.assertEqual(main([str(source), "--review-masks", "-o", str(target)]), 1)
        self.assertFalse(target.exists())

    def test_privacy_menu(self):
        from transcribe import choose_privacy

        for answer, expected in [("", "review"), ("2", "masks"), ("3", "auto"), ("4", "off")]:
            with (
                redirect_stdout(io.StringIO()),
                patch("sys.stdin.isatty", return_value=True),
                patch("sys.stdout.isatty", return_value=True),
                patch("builtins.input", return_value=answer),
            ):
                self.assertEqual(choose_privacy(), expected)

    def test_explicit_unredacted_export(self):
        source = self.root / "input.json"
        source.write_text(self.raw)
        for flag in ("--no-redact", "--auto"):
            target = self.root / flag
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(source), flag, "-o", str(target)]), 0)
            for name in ("lecture.txt", "lecture.srt", "notes-0001.md"):
                text = (target / name).read_text()
                self.assertEqual("test@example.org" in text, flag == "--no-redact")

    def test_review_cancellation(self):
        source = self.root / "input.json"
        source.write_text(self.raw)
        target = self.root / "out"
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(source), "-o", str(target)]), 1)
        self.assertFalse(target.exists())


class ProgressTests(unittest.TestCase):
    def test_eta_and_completion(self):
        from lecture.progress import Progress

        console = io.StringIO()
        with redirect_stderr(console), patch("lecture.progress.monotonic", return_value=0):
            progress = Progress()
            progress.consume(b"main: processing '-' (1600000 samples, 100.0 sec), 2 threads")
            self.assertEqual(progress.duration, 100)
            with patch("lecture.progress.monotonic", return_value=10):
                progress.update(25)
                progress.update(15)
                progress.draw()
                self.assertIn("25%", console.getvalue())
                self.assertIn("00:00:30", console.getvalue())
                progress.update(101)
                progress.draw()
                self.assertNotIn("100%", console.getvalue())
                progress.draw(done=True)
                self.assertIn("100%", console.getvalue())

    def test_stream(self):
        import subprocess
        import sys

        from lecture.progress import Progress, collect

        console = io.StringIO()
        code = """import sys
print('ggml_metal_init: device',file=sys.stderr)
print('whisper_print_progress_callback: progress =  50%',file=sys.stderr)
print('private diagnostic',file=sys.stderr)
print('[01:01:01.200 --> 01:01:05.300]  private content')
"""
        with (
            redirect_stderr(console),
            subprocess.Popen(
                [sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE
            ) as proc,
        ):
            progress = Progress()
            rows = collect(proc, progress)
        self.assertTrue(progress.metal)
        self.assertEqual(progress.percent, 50)
        self.assertNotIn("private", console.getvalue())
        self.assertEqual(rows[0]["offsets"], {"from": 3661200, "to": 3665300})
