#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p models
verify() {
    printf '%s  %s\n' "$sha" "$1" | shasum -a 256 -c -
}
fetch_model() (
    repo=$1 name=$2 sha=$3
    if test -f "models/$name"; then
        verify "models/$name"
        exit
    fi
    tmp=$(mktemp models/download.XXXXXXXX)
    trap 'rm -f "$tmp"' EXIT
    curl -fsSL --retry 3 --proto '=https' "https://huggingface.co/$repo/resolve/main/$name" -o "$tmp"
    verify "$tmp"
    mv "$tmp" "models/$name"
)
fetch_model ggerganov/whisper.cpp ggml-large-v3-turbo-q5_0.bin 394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2
fetch_model ggml-org/whisper-vad ggml-silero-v6.2.0.bin 2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987
