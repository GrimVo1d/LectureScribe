![LectureScribe — Python 3.11+, macOS Metal, Docker CPU, MIT](docs/lecturescribe.svg)

**Transcribe lectures offline** with Whisper and FFmpeg. LectureScribe supports Russian speech with English technical terms and exports plain text, SRT subtitles and timestamped Markdown.

## Quick start

Put recordings in `input/` and run the commands from the project root. Supported formats include WebM, AVI, MP4, MKV, MP3 and WAV. The first setup downloads dependencies and models.

**Apple Silicon · Metal** — requires Homebrew and Python 3.11+.

```sh
brew install python ffmpeg whisper.cpp
sh scripts/download-model.sh
./scripts/start-mac.command input --eco
```

**Docker Desktop on macOS · CPU** — start Docker Desktop first.

```sh
sh scripts/download-model.sh
docker --context desktop-linux compose --env-file /dev/null build transcribe
./scripts/start-docker.command input --eco
```

<details>
<summary>Linux · Docker Engine and Compose v2+</summary>

Install `curl` and `shasum` for the model downloader. Repeat the export in each new shell.

```sh
export LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)"
sh scripts/download-model.sh
docker compose --env-file /dev/null build transcribe
docker compose --env-file /dev/null run --rm --pull never transcribe input --eco
```

</details>

After setup, repeat the last command. Results appear in `output/<id>/`. The queue skips completed recordings. Pass a file such as `input/lesson.webm` instead of `input` to process it again.

## Privacy

The terminal prompts are in Russian. Press Enter at the menu for full review or pass a flag to skip the menu.

| Flag | Before saving |
| --- | --- |
| `--review` | Review every page. Enter a segment number to hide it, `y` to approve or Enter to cancel. |
| `--review-masks` | Review detected matches only. Press Enter to hide, `n` to keep or `q` to cancel. |
| `--auto` | Apply automatic redaction without review. |
| `--no-redact` | Save without redaction, including personal data. |

**Automatic redaction can miss personal data.** Use `--review` for sensitive recordings. The Mac launcher and Docker container block network access during processing. Direct Python runs bypass the Mac sandbox.

## Settings

Use `--eco` for lower CPU priority, `--balanced` for the default four threads or `--performance` for eight. Edit the [glossary](config/terms.toml) for course terminology and [settings](config/settings.toml) for language and speech detection.

Try the [synthetic example](docs/synthetic.json) without models or FFmpeg using Python 3.11+.

```sh
python3 -B transcribe.py docs/synthetic.json --auto -o output/demo
cat output/demo/lecture.txt
```

[MIT license](LICENSE) · [Whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [FFmpeg](https://ffmpeg.org/)
