#!/usr/bin/env bash
# Run homelab-daily-diagnostic.sh on the homelab host over SSH and save a dated report.
set -euo pipefail

HOST="${HOMELAB_SSH_HOST:-homelab2@192.168.1.213}"
SCRIPT_NAME="homelab-daily-diagnostic.sh"
REMOTE_SCRIPT="/opt/stacks/scripts/${SCRIPT_NAME}"
LOCAL_SCRIPT="$(cd "$(dirname "$0")" && pwd)/${SCRIPT_NAME}"
REPORT_DIR="$(cd "$(dirname "$0")/.." && pwd)/reports/daily"
REPORT_DATE="$(date +%Y-%m-%d)"
REPORT_FILE="${REPORT_DIR}/${REPORT_DATE}.md"

mkdir -p "$REPORT_DIR"

SSH_OPTS=(
  -o StrictHostKeyChecking=no
  -o ConnectTimeout=15
  -o ServerAliveInterval=10
  -o ServerAliveCountMax=3
)

run_ssh() {
  if [ -n "${HOMELAB_SSH_PASSWORD:-}" ] && command -v sshpass >/dev/null 2>&1; then
    sshpass -p "$HOMELAB_SSH_PASSWORD" ssh "${SSH_OPTS[@]}" "$HOST" "$@"
  else
    ssh "${SSH_OPTS[@]}" "$HOST" "$@"
  fi
}

copy_script() {
  if [ -n "${HOMELAB_SSH_PASSWORD:-}" ] && command -v sshpass >/dev/null 2>&1; then
    sshpass -p "$HOMELAB_SSH_PASSWORD" scp "${SSH_OPTS[@]}" "$LOCAL_SCRIPT" "${HOST}:${REMOTE_SCRIPT}"
  else
    scp "${SSH_OPTS[@]}" "$LOCAL_SCRIPT" "${HOST}:${REMOTE_SCRIPT}"
  fi
}

echo "Syncing diagnostic script to ${HOST}..."
copy_script
run_ssh "chmod +x ${REMOTE_SCRIPT}"

echo "Running diagnostic on ${HOST}..."
if run_ssh "bash ${REMOTE_SCRIPT}" > "$REPORT_FILE"; then
  echo "Report written to ${REPORT_FILE}"
else
  {
    printf '# Homelab Daily Diagnostic — %s\n\n' "$REPORT_DATE"
    printf 'Generated: `%s`\n\n' "$(date -Is)"
    printf '## Remote run failed\n\n'
    printf 'Could not complete SSH diagnostic to `%s`.\n\n' "$HOST"
    printf 'Common causes: CrowdSec sshd ban, host offline, wrong credentials, or cloud agent outside LAN.\n'
  } > "$REPORT_FILE"
  echo "Remote run failed; wrote failure stub to ${REPORT_FILE}" >&2
  exit 1
fi
