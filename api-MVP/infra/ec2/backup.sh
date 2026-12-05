#!/usr/bin/env bash
set -euo pipefail
cd "${DEPLOY_DIR:-/opt/blb/api-MVP}"
backup_dir="${BACKUP_DIR:-/opt/blb/backups}"
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup_dir/postgres-$stamp.dump"
chmod 600 "$backup_dir/postgres-$stamp.dump"
find "$backup_dir" -type f -name 'postgres-*.dump' -mtime +14 -delete
echo "Encrypted EBS protects local backup at rest; configure authorized versioned encrypted off-instance backups separately."
