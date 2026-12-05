# Homelab inventory (sanitized)

Host: Dell OptiPlex (Ubuntu + Docker), LAN `192.168.1.213`, user `homelab2`.
Stacks: `/opt/stacks`. Public portfolio: [lab.chrismaldonado.net](https://lab.chrismaldonado.net) (Cloudflare Pages project `christopher-lab`).

## Mail

| Piece | Role |
|-------|------|
| Stalwart | IMAP 993, SMTP 465/587/25; LE certs for `mx` + `mail`; outbound via Resend relay |
| Roundcube | Webmail `127.0.0.1:3016` |
| cloudflared-mail | Tunnel hostname `mail.dobasmp.net` → Roundcube |
| mail-setup | nginx `127.0.0.1:3017` for mobileconfig (no secrets in git) |
| DNS | MX → `mx.dobasmp.net` → WAN A (DNS-only); AdGuard rewrites `mx`/`mail` → LAN on Wi‑Fi |
| Clients | iPhone Mail: `mx.dobasmp.net` 993/465; cellular uses Tailscale (exit node + LAN access) |

Do not commit Stalwart `.env`, tunnel tokens, WireGuard private keys, or password-bearing mobileconfigs.

## WAN port forwards (router) — keep minimal

Forward **only** these to `192.168.1.213` if still required:

| Port | Service |
|------|---------|
| 25565 | Minecraft (TCPShield / direct). Prefer proxy-only if possible. |

Do **not** forward mail (25/465/587/993) if using Resend ingest — host firewall also **DROPs** WAN mail and only allows LAN / Tailscale / Docker. Do not forward RCON, panel, Wings, or admin UIs.

Host applies `homelab-harden-fw.service` on boot (RCON lock, WAN mail drop, SSH/MC rate limits, SFTP LAN-only). **SSH is publickey-only** for `homelab2`.

Minecraft admin UI: `https://panel.dobasmp.net` (Pterodactyl). Wings: `https://wings.dobasmp.net`. Game data under `/var/lib/pterodactyl/volumes/<uuid>/`.

Stalwart has built-in auth auto-ban. CrowdSec (Caddy + sshd) + OpenCanary + Wazuh remain on-box.

## Kismet (removed)

**2026-11-06:** Channel hops on the USB Archer T9UH (`rtw88_8814au`) spam kernel `WARNING`s and filled tens of GB of `kern.log`/`syslog`, which was the leading cause of random host unresponsiveness. Service was masked.

**2026-11-12:** Kismet **fully removed** (packages, unit, `/etc/kismet`, `/var/log/kismet`, apt source, Homepage tile, portfolio copy). Do not reinstall. Recover still kills/remasks if it somehow reappears. Size-based logrotate remains: `/etc/logrotate.d/homelab-rsyslog-size`. Removal script: `scripts/host-remove-kismet.sh`.

**Also 2026-11-06:** Dynatrace OneAgent **masked/disabled** and `/etc/ld.so.preload` cleared (broke ntopng and other native bins). `stalwart-ensure.sh` made idempotent so a running orphan container no longer restart-loops the unit.

**2026-11-12 ops:** Cleared leftover kismet/Dynatrace logs, fixed logrotate duplicate config, Sunday `homelab-post-reboot-check` prefers Maintenant + LAN probes (CF TLS curl failures are WARN when containers are healthy).

## Self-heal / never-offline guards (2026-11-07)

| Layer | What it does |
|-------|----------------|
| `homelab-recover.timer` (every 3 min) | **Idle fast path** when healthy (no `autostart-all`). Forever-off remask, start exited containers only when needed, never restart MC/Valheim for unhealthy, never start legacy `minecraft.service` (12G landmine). Full compose at most every 6h or when something is down. Runs Nice=19 / idle IO / 20% CPUQuota. |
| systemd + watchdog | `RuntimeWatchdogSec=30s` via Intel `iTCO_wdt` (softdog fallback) — hard hang → auto reboot |
| Pressure test | `scripts/homelab-pressure-test.sh` (root) — proves kismet cannot start, recover remasks, Docker heal works |
| Install | `scripts/install-homelab-watchdog.sh` |

Power cut still needs BIOS **AC Recovery = Power On / Last State** on the OptiPlex; software cannot wake a machine with no power.

## Home Assistant (2026-11-12)

Docker stack: `/opt/stacks/homeassistant` (`homeassistant` container, host network `:8123`). UI: `https://ha.chrismaldonado.net` (LAN AdGuard rewrite) or `http://192.168.1.213:8123`. Toyota NA custom component preinstalled (`custom_components/toyota_na` from widewing/ha-toyota-na). User enters Toyota app credentials only in the HA integration UI (never in chat/git). Install/refresh script: `scripts/host-install-homeassistant.sh`.

## Public site

| Path | Role |
|------|------|
| `site/` | Pages snapshot (`index.html`, JS/CSS, `functions/`) |
| `scripts/deploy_pages.sh` | Deploy to Cloudflare Pages |
| `scripts/sync_site.sh` | Status JSON → deploy when changed |

## Disk encryption

Root is still **plaintext ext4** on `/dev/sda2` (Toshiba KSG60ZSE). Kernel reports no TPM (`ima: No TPM chip found`). Duress shred is installed (`homelab-duress.path`) but **refuses to overwrite** until LUKS exists. TPM seal needs BIOS TPM 2.0 enabled, then an **offline** LUKS conversion (live USB). Procedure: `scripts/luks-tpm-duress.md`. Do not enable ATA/OPAL passwords on the live disk.

See `README.md`. Prefer useful services over dashboards. No Nextcloud/Postgres major bumps without a plan. Never recommend Vaultwarden.
