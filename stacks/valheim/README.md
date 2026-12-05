# Valheim stack (OptiPlex)

Docker image: `ghcr.io/lloesche/valheim-server`. Tuned for 3–4 players alongside Minecraft.

## Resources

| Limit | Value |
|-------|-------|
| RAM hard cap | 6 GB |
| RAM reservation | 2 GB (raised by priority script when busy) |
| CPU | 3.0 cores max, shares adjusted by player count |
| MC heap (companion change) | `-Xmx8G` (was 12G) |

## Connect

- **Hostname:** `valheim.dobasmp.net:2456` (Cloudflare DNS → WAN IP; AdGuard LAN rewrite → `192.168.1.213`)
- Still include **`:2456`** in Steam — Valheim is UDP game traffic, not an HTTP site
- Password: host `/opt/stacks/valheim/.env` → `SERVER_PASS`
- Community browser listing: **on** (`SERVER_PUBLIC=true`)
- Crossplay: **off** (Steam-only) — set `CROSSPLAY=true` in compose if you need Xbox/Game Pass
- World modifiers (vanilla): **raids=none**, **resources=more** via `SERVER_ARGS` (no ValheimPlus)

## WAN / public join

Game ports bind on `0.0.0.0` (UDP **2456–2458**). Forward those to `192.168.1.213` on the router. DNS name does **not** remove the need for those UDP forwards. Status HTTP stays on `127.0.0.1:9080` only.

## Status

`http://127.0.0.1:9080/status.json` on the host (used by `homelab-game-priority`).

## Priority

`homelab-game-priority.timer` compares MC RCON player count vs Valheim status and sets Docker CPU shares.

## Autostart / self-heal

- Compose: `restart: unless-stopped`
- Boot + watchdog: `homelab-valheim-ensure.timer` → `/usr/local/bin/homelab-valheim-ensure.sh` (`docker compose up -d` in `/opt/stacks/valheim`)
- Also covered by `homelab-recover` → `autostart-all.sh`
