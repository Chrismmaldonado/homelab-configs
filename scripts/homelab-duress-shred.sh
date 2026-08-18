#!/bin/bash
# Tamper / duress shred for LUKS + TPM2.
# Only effective if the machine is powered on and already using LUKS/TPM.
# Refuses to dd an unencrypted filesystem (would just destroy the homelab).

set -euo pipefail
YES="${1:-}"
if [[ "${HOMELAB_DURESS:-}" != "1" && "$YES" != "--yes" ]]; then
  echo "usage: HOMELAB_DURESS=1 $0   OR   $0 --yes" >&2
  exit 2
fi

log() { echo "$(date -Is) duress: $*"; logger -t homelab-duress "$*"; }

shred_tpm() {
  if [[ ! -e /dev/tpmrm0 && ! -e /dev/tpm0 ]]; then
    log "no TPM device"
    return 1
  fi
  if command -v systemd-cryptenroll >/dev/null; then
    for n in /dev/mapper/*; do
      [[ -b "$n" ]] || continue
      src=$(cryptsetup status "$(basename "$n")" 2>/dev/null | awk '/device:/ {print $2}')
      [[ -n "$src" ]] || continue
      systemd-cryptenroll --wipe-slot=tpm2 "$src" 2>/dev/null && log "wiped TPM2 slot on $src" || true
    done
  fi
  if command -v tpm2_clear >/dev/null; then
    tpm2_clear -c p 2>/dev/null || tpm2_clear 2>/dev/null || true
    log "tpm2_clear attempted"
  fi
  return 0
}

shred_luks_headers() {
  local found=0
  local dev
  for dev in /dev/sda2 /dev/sda /dev/nvme0n1p2 /dev/nvme0n1 /dev/mapper/*; do
    [[ -b "$dev" ]] || continue
    if cryptsetup isLuks "$dev" 2>/dev/null; then
      found=1
      log "wiping LUKS header on $dev"
      # LUKS2 header is typically 16 MiB; overwrite twice then the primary superblock region.
      dd if=/dev/urandom of="$dev" bs=1M count=32 conv=fsync status=none || true
      cryptsetup luksErase "$dev" 2>/dev/null || true
    fi
  done
  if [[ "$found" -eq 0 ]]; then
    log "no LUKS volumes — refusing to overwrite ext4 (that is not encryption, it is deleting the homelab)"
    return 1
  fi
  return 0
}

log "START"
tpm_ok=0
luks_ok=0
shred_tpm && tpm_ok=1 || true
shred_luks_headers && luks_ok=1 || true
sync
log "done tpm=$tpm_ok luks=$luks_ok"
# Drop plaintext keys in RAM.
systemctl poweroff --force --force || echo o > /proc/sysrq-trigger
