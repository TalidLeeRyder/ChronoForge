#!/usr/bin/env bash
# Run from the Compose directory. The app stores immutable blobs by digest.
set -euo pipefail
umask 077
dst="${1:-backups}/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$dst"
docker compose exec -T postgres pg_dump -Fc -U forge forge </dev/null > "$dst/forge.dump"
docker compose exec -T postgres pg_restore -l < "$dst/forge.dump" >/dev/null
docker compose exec -T app tar -C /app/artifacts -czf - data </dev/null > "$dst/data.tgz"
tar -tzf "$dst/data.tgz" >/dev/null
docker compose images > "$dst/images"
(cd "$dst" && sha256sum forge.dump data.tgz images > SHA256SUMS)
echo "$dst"
