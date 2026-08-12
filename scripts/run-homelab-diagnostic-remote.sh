#!/usr/bin/env bash
# Run homelab-daily-diagnostic.sh on the homelab via SSH (for Cursor automation).
set -euo pipefail

HOST="${HOMELAB_SSH_HOST:-192.168.1.213}"
USER="${HOMELAB_SSH_USER:-homelab2}"
PORT="${HOMELAB_SSH_PORT:-22}"
REMOTE_SCRIPT="/opt/stacks/scripts/homelab-daily-diagnostic.sh"
LOCAL_REPORT_DIR="${1:-reports/daily}"

if [ -z "${HOMELAB_SSH_PASSWORD:-}" ] && [ ! -f "${HOMELAB_SSH_KEY:-$HOME/.ssh/id_ed25519}" ]; then
  echo "Set HOMELAB_SSH_PASSWORD or HOMELAB_SSH_KEY for authentication." >&2
  exit 1
fi

SSH_OPTS=(-o StrictHostKeyChecking=accept-new -o ConnectTimeout=20 -p "$PORT")
if [ -n "${HOMELAB_SSH_PASSWORD:-}" ]; then
  command -v sshpass >/dev/null || { echo "sshpass required for password auth" >&2; exit 1; }
  SSH=(sshpass -p "$HOMELAB_SSH_PASSWORD" ssh "${SSH_OPTS[@]}")
else
  SSH=(ssh -i "${HOMELAB_SSH_KEY:-$HOME/.ssh/id_ed25519}" "${SSH_OPTS[@]}")
fi

DATE="$(date +%Y-%m-%d)"
mkdir -p "$LOCAL_REPORT_DIR"

echo "Connecting to ${USER}@${HOST}:${PORT}..."
if ! "${SSH[@]}" "${USER}@${HOST}" "test -x ${REMOTE_SCRIPT}" 2>/dev/null; then
  echo "Remote script missing; uploading..."
  "${SSH[@]}" "${USER}@${HOST}" "mkdir -p /opt/stacks/scripts /opt/stacks/reports/daily"
  scp -P "$PORT" -o StrictHostKeyChecking=accept-new \
    "$(dirname "$0")/homelab-daily-diagnostic.sh" \
    "${USER}@${HOST}:${REMOTE_SCRIPT}"
  "${SSH[@]}" "${USER}@${HOST}" "chmod +x ${REMOTE_SCRIPT}"
fi

REMOTE_REPORT="/opt/stacks/reports/daily/${DATE}.md"
"${SSH[@]}" "${USER}@${HOST}" "$REMOTE_SCRIPT" >/dev/null
"${SSH[@]}" "${USER}@${HOST}" "cat ${REMOTE_REPORT}" > "${LOCAL_REPORT_DIR}/${DATE}.md"
echo "Report saved to ${LOCAL_REPORT_DIR}/${DATE}.md"
