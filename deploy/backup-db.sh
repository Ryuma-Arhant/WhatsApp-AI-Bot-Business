#!/usr/bin/env bash
# Daily SQLite backup to a Cloud Storage bucket. Install with:
#   crontab -e   →   0 3 * * * /home/$USER/bot/deploy/backup-db.sh gs://YOUR_BUCKET
set -euo pipefail
BUCKET="${1:?usage: backup-db.sh gs://bucket}"
cd "$(dirname "$0")/.."
STAMP=$(date -u +%Y%m%d-%H%M%S)
# sqlite3 .backup takes a consistent copy even while the bot is writing (WAL mode)
docker compose -f docker-compose.prod.yml exec -T bot \
  python -c "import sqlite3; s=sqlite3.connect('data/whatsapp_bot.db'); d=sqlite3.connect('data/backup.db'); s.backup(d); d.close()"
gcloud storage cp data/backup.db "$BUCKET/whatsapp_bot-$STAMP.db"
rm -f data/backup.db
