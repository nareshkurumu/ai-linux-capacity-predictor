#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
work=$(mktemp -d "$PWD/dist/stage.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/capacity/wheels"
cp -r *.py .streamlit requirements.* scripts monitoring k8s tests README.md Dockerfile .dockerignore "$work/capacity/"
if [[ -n "${WHEELHOUSE:-}" ]]; then
  cp "$WHEELHOUSE"/*.whl "$work/capacity/wheels/"
else
  python3.12 -m pip download --only-binary=:all: -r requirements.lock -d "$work/capacity/wheels"
fi
(
  cd "$work/capacity"
  find . -name '*.pyc' -delete
  find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum >SHA256SUMS
)
tar -C "$work" -cf dist/capacity-offline-linux-x86_64.tar capacity
