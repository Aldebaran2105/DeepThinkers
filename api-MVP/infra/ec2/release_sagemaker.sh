#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

release=${1:?Pass the staged release directory}
optimization_path=${2:?Pass the prediction optimization route}
cd /opt/blb/api-MVP
exec 9>/opt/blb/.release.lock
flock -n 9
compose=(docker compose -f compose.yaml -f compose.prod.yaml)
old_container=$("${compose[@]}" ps -q api)
old_image=$(docker inspect --format '{{.Image}}' "$old_container")
backup_tag="blb-api:before-$(basename "$release")"
docker image tag "$old_image" "$backup_tag"

"${compose[@]}" exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$release/postgres.dump"
test -s "$release/postgres.dump"
tar -tf "$release/api.tar.gz" > "$release/manifest"
while IFS= read -r name; do
  if [[ -f "$name" ]]; then printf '%s\n' "$name"; fi
done < "$release/manifest" > "$release/previous-files"
tar -cf "$release/previous.tar" -T "$release/previous-files"

cutover=0
rollback() {
  local error=$?
  trap - ERR
  echo "Release failed (exit $error); previous image: $backup_tag" >&2
  if (( cutover )); then
    cat > "$release/rollback.yaml" <<EOF
services:
  api:
    image: ${backup_tag}
    command: [uvicorn, 'app.main:app', --host, '0.0.0.0', --port, '8000', --proxy-headers]
EOF
    "${compose[@]}" -f "$release/rollback.yaml" up -d --no-deps --no-build --wait api || true
    "${compose[@]}" exec -T nginx nginx -s reload || true
  fi
  exit "$error"
}
trap rollback ERR
tar -xf "$release/api.tar.gz" --no-same-owner --no-same-permissions
while IFS= read -r name; do chmod 0644 -- "$name"; done < "$release/manifest"
chmod 0755 app/modules/predictions app/modules/optimization app/modules/analytics
"${compose[@]}" config --quiet
"${compose[@]}" build api
"${compose[@]}" run --rm --no-deps api alembic upgrade head
"${compose[@]}" run --rm --no-deps api python scripts/seed_sagemaker_catalog.py
cutover=1
"${compose[@]}" up -d --no-deps --no-build --wait api
"${compose[@]}" exec -T nginx nginx -s reload
"${compose[@]}" exec -T api python scripts/smoke_sagemaker_release.py --optimization-path "$optimization_path"
test "$("${compose[@]}" ps --status running -q simulator | wc -l)" -eq 1
"${compose[@]}" ps --format 'table {{.Service}}\t{{.Status}}'
