#!/usr/bin/env bash
# Idempotent environment setup for the cloud sandbox (Linux) or a dev machine.
set -e
if ! command -v ffmpeg >/dev/null 2>&1; then
  (sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg espeak-ng) || (apt-get update -qq && apt-get install -y -qq ffmpeg espeak-ng)
fi
python3 -m pip install -q -r requirements.txt
python3 -m spacy download en_core_web_sm -q >/dev/null 2>&1 || true
echo "setup ok: $(ffmpeg -version | head -1)"
