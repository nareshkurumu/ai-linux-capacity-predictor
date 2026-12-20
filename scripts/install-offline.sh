#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
sha256sum -c SHA256SUMS
python3.12 -m venv .venv
.venv/bin/python -m pip --isolated install --disable-pip-version-check --no-index --find-links=./wheels --only-binary=:all: -r requirements.lock
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s tests -v
