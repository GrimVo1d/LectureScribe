#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
ulimit -c 0
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
for tool in python3 ffmpeg whisper-cli sandbox-exec; do
    command -v "$tool" >/dev/null || { echo "Не найден $tool"; exit 1; }
done
if [ -L output ]; then
    echo "Используйте локальную папку output без символической ссылки."
    exit 1
fi
mkdir -p input output
echo "LectureScribe · macOS · Metal"
exec /usr/bin/sandbox-exec -D "DEST=$(pwd -P)/output" -p '
(version 1)
(allow default)
(deny network*)
(deny file-write*)
(allow file-write* (subpath (param "DEST")) (literal "/dev/null"))
' /usr/bin/env -i PATH="$PATH" HOME=/tmp LANG=en_US.UTF-8 \
    python3 -B -E -s -S transcribe.py "$@"
