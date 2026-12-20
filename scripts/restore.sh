#!/usr/bin/env bash
# Restore a pg_dump (.dump) backup:  ./scripts/restore.sh backups/dating_YYYY-MM-DD_HH-MM.dump
# On Railway: download the file from the admin's Telegram chat and run with DATABASE_URL set to the DB public URL.
set -euo pipefail
FILE="$1"
if [ -n "${DATABASE_URL:-}" ]; then
  pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" "$FILE"
else
  docker compose stop bot
  docker compose exec -T db sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$FILE"
  docker compose start bot
fi
echo "Restored from $FILE"
