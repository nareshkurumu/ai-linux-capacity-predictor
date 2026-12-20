#!/usr/bin/env bash
set -o pipefail
# On a connected Linux build machine with Docker and CPython 3.12.
set -eu
cd "$(dirname "$0")/.."
image=nareshkurumu/ai-linux-capacity-predictor:1.0.0
mkdir -p dist
python3.12 -m pip download --only-binary=:all: -r requirements.lock -d wheels
docker pull python:3.12-slim-bookworm
docker build --network=none --pull=false -t "$image" .
id=$(docker run -d --pull=never --network none --read-only --tmpfs /tmp --tmpfs /data:uid=10001,gid=10001 "$image")
trap 'docker rm -f "$id" >/dev/null' EXIT
for i in $(seq 1 30); do
  if docker exec "$id" python health.py 2>/dev/null; then
    docker save "$image" | gzip >dist/capacity-image.tar.gz.tmp
    gzip -t dist/capacity-image.tar.gz.tmp
    mv dist/capacity-image.tar.gz.tmp dist/capacity-image.tar.gz
    (cd dist && sha256sum capacity-image.tar.gz >image.sha256)
    exit 0
  fi
  sleep 2
done
docker logs "$id"
exit 1
