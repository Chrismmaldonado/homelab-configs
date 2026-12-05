#!/bin/bash
# Vexrack GLPI backup -> Cloudflare R2 (or any S3-compatible) via restic.
# One-time setup:
#   1. Enable R2 in the Cloudflare dashboard (free tier 10GB, zero egress)
#   2. Create R2 API token (dashboard -> R2 -> Manage API tokens) with read/write
#   3. Put values in /opt/stacks/glpi/.env.backup (copy this file's vars)
#   4. apt-get install -y restic  (or docker run restic/restic)
#   5. restic init once, then cron this script nightly
#
# .env.backup contents:
#   export AWS_ACCESS_KEY_ID=<r2 access key>
#   export AWS_SECRET_ACCESS_KEY=<r2 secret>
#   export RESTIC_PASSWORD=<already in secrets.env>
#   export RESTIC_REPOSITORY=s3:https://b049b28a9216c24330e70045576d784f.r2.cloudflarestorage.com/vexrack-backups
set -e
source /opt/stacks/glpi/.env.backup
STAMP=$(date +%Y%m%d-%H%M%S)
WORK=$(mktemp -d)
# hot-consistent DB dump + volume data
docker exec glpi-db mysqldump -uglpi -p"$(grep GLPI_DB_PASSWORD /opt/stacks/glpi/.env | cut -d= -f2)" glpi > "$WORK/glpi-db.sql"
docker run --rm -v glpi_glpi_data:/data -v "$WORK":/out alpine sh -c 'cd /data && tar czf /out/glpi-data.tgz .'
docker run --rm -v glpi_db_data:/data -v "$WORK":/out alpine sh -c 'cd /data && tar czf /out/db-files.tgz .' || true
cp /opt/stacks/glpi/.env "$WORK/glpi.env.plain" 2>/dev/null || true
cp -r /opt/stacks/glpi/ticket-ingest "$WORK/ticket-ingest" 2>/dev/null || true
restic backup "$WORK" --tag glpi --tag "$STAMP"
restic forget --keep-daily 14 --keep-weekly 8 --prune
rm -rf "$WORK"
echo "backup done $STAMP"
