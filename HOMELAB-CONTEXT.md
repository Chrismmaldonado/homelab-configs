# Homelab inventory (sanitized)

Host: Dell OptiPlex (Ubuntu + Docker), LAN `192.168.1.213`, user `homelab2`.
Stacks: `/opt/stacks`. Public portfolio: [christopher.isageek.net](https://christopher.isageek.net) (Cloudflare Pages project `christopher-lab`).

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

## New router / house move

`homelab-adopt-lan.sh` (systemd + networkd-dispatcher) records the **ethernet gateway MAC**. Reboots and ISP WAN-IP changes are ignored. A different router MAC rebinds firewall LAN CIDR, Docker LAN publishes, AdGuard rewrites, Tailscale subnet route, and mail DNAT. It does **not** configure the router. **Minecraft TCP 25565** is still a manual port forward to the new LAN IP. Tunnels do not need forwards.

Minecraft admin UI: `https://panel.dobasmp.net` (Pterodactyl). Wings: `https://wings.dobasmp.net`. Game data under `/var/lib/pterodactyl/volumes/<uuid>/`.

Stalwart has built-in auth auto-ban. CrowdSec (Caddy + sshd) + OpenCanary + Wazuh remain on-box.

## Kismet (Wi-Fi WIDS)

USB Archer T9UH in monitor mode on the OptiPlex; Ethernet stays the uplink. Service: `kismet.service`, UI `http://192.168.1.213:2501` (LAN/Tailscale only; host firewall drops WAN to 2501). Do not Cloudflare-tunnel or orange-cloud it. Logs: `/var/log/kismet` (`log_types=kismet`, no 24/7 pcapng). Homepage tile + portfolio copy only — no public console.

## Public site

| Path | Role |
|------|------|
| `site/` | Pages snapshot (`index.html`, JS/CSS, `functions/`) |
| `scripts/deploy_pages.sh` | Deploy to Cloudflare Pages |
| `scripts/sync_site.sh` | Status JSON → deploy when changed |

## Disk encryption

Root is still **plaintext ext4** on `/dev/sda2` (Toshiba KSG60ZSE). Kernel reports no TPM (`ima: No TPM chip found`). Duress shred is installed (`homelab-duress.path`) but **refuses to overwrite** until LUKS exists. TPM seal needs BIOS TPM 2.0 enabled, then an **offline** LUKS conversion (live USB). Procedure: `scripts/luks-tpm-duress.md`. Do not enable ATA/OPAL passwords on the live disk.

See `README.md`. Prefer useful services over dashboards. No Nextcloud/Postgres major bumps without a plan. Never recommend Vaultwarden.
