#!/bin/bash
set -euo pipefail
umask 077

ROOT=/opt/blb/api-MVP
SECRET_ARN=${1:?Pass the initial administrator secret ARN}
AWS_REGION=${AWS_REGION:-us-east-1}
cd "$ROOT"

if [[ ! -f .env ]]; then
  APP_SECRET=$(openssl rand -hex 32)
  POSTGRES_PASSWORD=$(openssl rand -hex 32)
  NEO4J_PASSWORD=$(openssl rand -hex 32)
  SENSOR_API_KEY=$(openssl rand -hex 32)
  cat > .env <<EOF
APP_ENV=production
APP_NAME=BLB API
API_PREFIX=/api/v1
SECRET_KEY=$APP_SECRET
POSTGRES_DB=blb
POSTGRES_USER=blb
POSTGRES_PASSWORD=$POSTGRES_PASSWORD
DATABASE_URL=postgresql+psycopg://blb:$POSTGRES_PASSWORD@postgres:5432/blb
NEO4J_URI=bolt://neo4j:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=$NEO4J_PASSWORD
ACCESS_TOKEN_MINUTES=15
REFRESH_TOKEN_DAYS=14
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
CORS_ORIGINS=[]
SENSOR_API_KEY=$SENSOR_API_KEY
AWS_REGION=$AWS_REGION
SAGEMAKER_ENDPOINT_NAME=
WAVETEC_MODE=mock
DEMO_MODE=true
HTTP_PORT=8080
SIMULATION_INTERVAL_SECONDS=5
SIMULATION_SEED=2026
SIMULATION_SCENARIO=steady
EOF
  chmod 600 .env
fi

# The script is safe to rerun after .env has already been created.
SENSOR_API_KEY=$(sed -n 's/^SENSOR_API_KEY=//p' .env | head -n 1)
if [[ -z "$SENSOR_API_KEY" ]]; then
  echo 'SENSOR_API_KEY is missing from .env' >&2
  exit 1
fi

docker compose build api simulator test
docker compose up -d postgres neo4j

for attempt in $(seq 1 120); do
  postgres_id=$(docker compose ps -q postgres)
  neo4j_id=$(docker compose ps -q neo4j)
  if [[ -n "$postgres_id" && -n "$neo4j_id" ]] \
    && [[ $(docker inspect --format '{{.State.Health.Status}}' "$postgres_id") == healthy ]] \
    && [[ $(docker inspect --format '{{.State.Health.Status}}' "$neo4j_id") == healthy ]]; then
    break
  fi
  if [[ $attempt -eq 120 ]]; then
    echo 'Database health timeout' >&2
    exit 1
  fi
  sleep 5
done

docker compose --profile test run --rm --no-deps test
docker compose run --rm --no-deps api alembic upgrade head

# The password is generated only on the instance. It is never printed to SSM output or logs.
DEMO_ADMIN_PASSWORD=$(openssl rand -hex 32)
aws secretsmanager put-secret-value --region "$AWS_REGION" --secret-id "$SECRET_ARN" \
  --secret-string "$DEMO_ADMIN_PASSWORD" --query VersionId --output text >/dev/null
DEMO_ADMIN_PASSWORD="$DEMO_ADMIN_PASSWORD" \
  docker compose run --rm --no-deps -e DEMO_ADMIN_PASSWORD api python scripts/seed_demo.py

docker compose up -d api nginx simulator

for attempt in $(seq 1 60); do
  if curl --fail --silent http://127.0.0.1:8080/health/ready >/dev/null; then
    break
  fi
  if [[ $attempt -eq 60 ]]; then
    echo 'API health timeout' >&2
    docker compose ps >&2
    exit 1
  fi
  sleep 5
done

DEMO_ADMIN_PASSWORD="$DEMO_ADMIN_PASSWORD" SENSOR_API_KEY="$SENSOR_API_KEY" \
BLB_API_BASE_URL="http://nginx/api/v1" \
  docker compose run --rm --no-deps -e DEMO_ADMIN_PASSWORD -e SENSOR_API_KEY -e BLB_API_BASE_URL \
  api python scripts/smoke_deployed_api.py
unset DEMO_ADMIN_PASSWORD APP_SECRET POSTGRES_PASSWORD NEO4J_PASSWORD SENSOR_API_KEY

docker compose ps
curl --fail --silent http://127.0.0.1:8080/health/ready
echo
