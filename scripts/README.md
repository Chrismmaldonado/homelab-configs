# scripts

Homelab automation for the live portfolio and day-to-day operation.

## fetch_status.py

Runs on the homelab host (cron, every minute):

1. Pulls Maintenant endpoint checks (`GET /api/v1/endpoints`)
2. Reads host CPU, RAM, disk from `/proc`
3. Merges deploy timestamp and incident note from local JSON files
4. Queries the Minecraft server for live player count
5. Writes `/opt/stacks/site/status.json`

## sync_site.sh

1. Runs `fetch_status.py`
2. Deploys to Cloudflare Pages when monitor state changes **or** every 10 minutes

## autostart-all.sh

Boot-time bring-up of every stack in dependency order. Installed as a systemd
unit after `docker.service`. Starts Maintenant (not Kuma/Beszel/Dozzle).

## valheim-ensure.sh

Keeps the Valheim stack up after reboot or if the container stops. Installed as
`/usr/local/bin/homelab-valheim-ensure.sh` with `homelab-valheim-ensure.service`
+ `.timer` (OnBootSec=60s, then every 2 minutes).

## homelab-recover.sh

Periodic watchdog (`homelab-recover.timer`, every 3 min). Idle path is ~0.5s and
skips `autostart-all` when healthy (game-safe: Nice=19, idle IO, 20% CPUQuota).
Never starts legacy `minecraft.service`. Never restarts MC/Valheim for unhealthy.
Full compose only if something is down or every 6h. Live path:
`/opt/stacks/homelab-recover.sh`.

## install-homelab-watchdog.sh

Loads `softdog` and sets systemd `RuntimeWatchdogSec` so a hard hang reboots the host.

## homelab-pressure-test.sh

Root-only checks: Kismet packages gone, OneAgent stays masked, recover remasks, Docker self-heal, watchdog armed.

## restic-backup.sh

Nightly encrypted backup to USB: stack configs + Nextcloud Postgres dump.

## homelab-cache-purge.sh

Daily safe cache cleanup (systemd timer `05:15`): Docker build/dangling image
prune, wrangler/npm caches, apt clean, journal vacuum, old `/tmp` files.
Does not prune in-use images or compose volumes.

## status-pages/refresh.sh

Static HTML status pages for Caddy and CrowdSec (services with no admin UI).

---

**Do not** commit credentials. Use host-local env files outside deploy paths.
