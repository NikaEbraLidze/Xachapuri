#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

if [[ ! -f ".env" ]]; then
  echo "ERROR: .env file not found in ${ROOT_DIR}. Copy .env.example to .env and fill in values."
  exit 1
fi

CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
echo "==> Pulling latest ${CURRENT_BRANCH} branch..."
git pull --ff-only origin "${CURRENT_BRANCH}"

echo "==> Building and starting production Docker stack..."
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build --remove-orphans

echo "==> Waiting for services to pass healthchecks..."
sleep 5
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps

echo "==> Checking local container health..."
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T gatekeeper \
  uv run --no-sync python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
docker compose -f docker-compose.yml -f docker-compose.prod.yml exec -T solana-adapter \
  uv run --no-sync python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8005/health').read().decode())"

echo "==> Deploy complete."
