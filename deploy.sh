#!/usr/bin/env bash
# One-command VPS setup for Ubuntu 22.04/24.04: installs Docker, enables it on boot, starts the stack.
set -euo pipefail
cd "$(dirname "$0")"
if ! command -v docker >/dev/null 2>&1; then
  echo ">> Installing Docker..."
  curl -fsSL https://get.docker.com | sh
fi
sudo systemctl enable --now docker
if [ ! -f .env ]; then
  cp .env.example .env
  echo ">> Created .env — fill in BOT_TOKEN, ADMIN_ID and POSTGRES_PASSWORD, then run ./deploy.sh again."
  exit 1
fi
mkdir -p logs backups
sudo docker compose up -d --build
sudo docker compose ps
echo ">> Done. Containers restart automatically after crashes and server reboots (restart: always)."
