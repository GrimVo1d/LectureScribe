#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
export PATH="$HOME/.docker/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin"
export LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)"
mkdir -p input output
echo "LectureScribe · Docker · CPU"
exec docker --context desktop-linux compose --env-file /dev/null run --rm --no-deps \
    --pull never transcribe "$@"
