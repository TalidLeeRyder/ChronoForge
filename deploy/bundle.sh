#!/usr/bin/env bash
# Prepare an isolated Linux amd64 Docker Compose build context from committed files.
set -euo pipefail
cd "$(dirname "$0")/.."
out=${1:?provide an absolute output path}
[[ "$out" == /* ]] || exit 2
mkdir -p "$out/build/wheels"
git archive HEAD chronoforge skills alembic alembic.ini pyproject.toml uv.lock frontend | tar -xf - -C "$out/build"
cp deploy/Dockerfile "$out/build/"
cp deploy/{compose.yaml,backup.sh,rebuild_vectors.py,check_lab.py,check_research.py} "$out/"
for model in embedder reranker; do
  if [[ -d artifacts/$model ]]; then cp -R "artifacts/$model" "$out/"; fi
done
git rev-parse --short HEAD > "$out/VERSION"
uv export --project "$out/build" --locked --no-dev --no-emit-project --output-file "$out/build/requirements.txt" >/dev/null
(cd "$out/build/frontend" && npm ci --no-audit --no-fund && npm run build)
cat >"$out/build/.dockerignore" <<'IGNORE'
*
!wheels/
!requirements.txt
!alembic.ini
!alembic/
!skills/
!chronoforge/
!frontend/
frontend/*
!frontend/dist/
IGNORE
if [[ ${PREPARE_WHEELS:-1} == 1 ]]; then
  docker run --rm --platform linux/amd64 -v "$out/build:/build" -w /build python:3.12-slim-bookworm python -m pip download --only-binary=:all: --require-hashes -r requirements.txt -d wheels
fi
