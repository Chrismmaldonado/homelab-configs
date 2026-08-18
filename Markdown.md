# Homelab session handoff (Jul 20–22, 2026)

**For the next agent:** read this file fully before changing the OptiPlex. Then read `HOMELAB-CONTEXT.md` and `C:/Users/chris/.cursor/homelab/secrets.env` (never print secret values). Prefer live host state over stale git.

**Transcript:** [Homelab session handoff](f30dd9bd-1195-493b-9ac0-58fe890be4c6)  
**Repo:** `C:\Users\chris\homelab-configs` → GitHub `Chrismmaldonado/homelab-configs`  
**Host:** Dell OptiPlex, Ubuntu + Docker, LAN `192.168.1.213`, user `homelab2`  
**Stacks:** `/opt/stacks` · Minecraft volumes often under `/var/lib/pterodactyl/volumes/`  
**Domain:** `*.dobasmp.net` · Portfolio: `christopher.isageek.net` (Cloudflare Pages)

---



## How the agent must operate (current truth)

1. **SSH is key-only.** Password/`plink -pw` no longer works. Use OpenSSH with `HOMELAB_SSH_KEY` (typically `C:\Users\chris\.ssh\id_ed25519`).
2. **Sudo** via `HOMELAB_SUDO_PASSWORD` in secrets (pipe to `sudo -S`; do not ask Chris for passwords already in secrets).
3. Change **live on the host first**, verify, sync/commit/push **only when asked**.
4. Never print secrets. Never commit `.env`, tokens, tunnel creds, or password-bearing mobileconfigs.
5. No Nextcloud/Postgres major bumps without a plan.
6. Minecraft: **hard-coded** `-Xms12G -Xmx12G`, ServerCore mobcap **120**, keep Lithium/VMP/C2ME **disabled**.
7. Prefer useful services over more dashboards.
8. Skills: `homelab-ops`, `homelab-deploy`, `minecraft-admin`.

**Cursor project rule:** `.cursor/rules/homelab.mdc` (`alwaysApply: true`) — Chris edits this as the system prompt. Point it at this file with something like: *Read* `Markdown.md` *for session handoff.*

---



## Current architecture snapshot



### Access & security


| Item                | State                                                                                                           |
| ------------------- | --------------------------------------------------------------------------------------------------------------- |
| SSH                 | Publickey only for `homelab2`; agent uses `HOMELAB_SSH_KEY`                                                     |
| Firewall            | `/usr/local/sbin/homelab-harden-fw.sh` via `homelab-harden-fw.service` on boot                                  |
| Firewall behavior   | RCON localhost; WAN mail **DROP** after LAN/Tailscale/Docker allow; SSH/MC rate limits; SFTP LAN/Tailscale only |
| CrowdSec            | Engine + Caddy firewall bouncer; sshd + auth.log acquis; collections include linux/http/caddy/sshd              |
| CrowdSec UI         | **Cloud Console** `https://app.crowdsec.net` (enrolled as watcher `homelab`)                                    |
| CrowdSec local page | **Removed** — no more `crowdsec.dobasmp.net` status HTML                                                        |
| Homepage CrowdSec   | Links to `https://app.crowdsec.net` (`target: _blank`), still watches container `crowdsec`                      |
| OpenCanary / Wazuh  | Still on-box                                                                                                    |
| Unattended upgrades | Security updates auto-install; **no auto-reboot** of services mid-day; quiet **weekly reboot ~5 AM** was agreed |
| Disk / TPM          | Root **unencrypted** ext4 `/dev/sda2`. No `/dev/tpmrm0` until BIOS TPM 2.0. Duress unit installed; LUKS conversion is offline (`scripts/luks-tpm-duress.md`) |




### Mail (Stalwart + Roundcube + Resend)


| Piece              | Role                                                                                                                   |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| Stalwart           | Local store / IMAP / SMTP; ports bound to localhost + LAN + Tailscale + docker0 (**not** WAN `0.0.0.0`)                |
| Roundcube          | Webmail via tunnel `https://mail.dobasmp.net` (was SnappyMail; UI replaced)                                            |
| Outbound           | Resend SMTP relay (improves deliverability vs raw home IP)                                                             |
| Inbound            | **Resend → mail-ingest** (webhook/poller) → Stalwart local SMTP — so public MX does **not** need to point at the house |
| Public A for mx/in | Removed / redirected away from home IP where possible                                                                  |
| Host firewall      | DROPs WAN mail (25/465/587/993) except LAN/TS/Docker                                                                   |
| Router             | Chris should **not** forward mail ports if still present — keep forwards minimal                                       |


**Goals Chris cared about:** local inbox ownership, free/practical daily mail, reduce home-IP exposure. True “untraceable / dark-web grade” anonymity was discussed and **not** the deploy target; Resend + binding + firewall hide home IP from casual MX/A lookups.

**UI / access notes (from session):** Roundcube IMAP/SMTP pointed at host `192.168.1.213` with proper SSL ports; `host.docker.internal` caused connect failures and was fixed. Phone mail worked when browser Roundcube had storage/SMTP issues at times — if Roundcube breaks, verify IMAP/SMTP host is LAN IP not docker.internal.

### Minecraft → Pterodactyl


| Item              | State                                                                                                                                                                                                                                |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Old               | MCSManager removed (`/opt/mcsmanager`, `mcsm-*` units)                                                                                                                                                                               |
| Old systemd       | `minecraft.service` **disabled**; game runs under Wings Docker                                                                                                                                                                       |
| Panel             | `https://panel.dobasmp.net` → `127.0.0.1:8090`                                                                                                                                                                                       |
| Wings             | `https://wings.dobasmp.net` → `127.0.0.1:8091`                                                                                                                                                                                       |
| Stack             | `/opt/stacks/pterodactyl/` (+ `wings/`); repo mirror `stacks/pterodactyl/`                                                                                                                                                           |
| Admin             | user `chris`, email `admin@dobasmp.net`; password in secrets `PTERODACTYL_*` and host `.panel-admin.env`                                                                                                                             |
| Server            | **The Boys**, UUID `d161204a-a9a0-46cd-b67e-45b1269a431a`                                                                                                                                                                            |
| Volume            | `/var/lib/pterodactyl/volumes/<uuid>/`                                                                                                                                                                                               |
| Join path         | `_minecraft._tcp.dobasmp.net` SRV → `tcpshield.dobasmp.net`; playit still relevant                                                                                                                                                   |
| Ports             | Game rebound to `0.0.0.0` for playit/WAN; SFTP later restricted                                                                                                                                                                      |
| Heap **critical** | Startup had `-Xms{{SERVER_MEMORY}}M -Xmx{{SERVER_MEMORY}}M` — raising panel memory **raised JVM heap** → OOM exit **137**. **Fixed:** hard-code **-Xms12G -Xmx12G**; container ceiling ~**14336 MB** for native/Geyser headroom only |
| Backups           | Host daily hardlink snapshots `/opt/minecraft/backups/snapshots` (7-day); Pterodactyl schedule **Daily backup** 04:00, limit 7                                                                                                       |
| Homepage          | Minecraft + Pterodactyl → panel                                                                                                                                                                                                      |
| Site              | Diagram updated: Java · Pterodactyl · :25565                                                                                                                                                                                         |
| Git               | At least one push during session (`77df6c1` on a cursor branch) — verify `git status` before assuming clean                                                                                                                          |


**Flaky reachability** during the session was mostly **MC OOM crashes**, not DNS.

### Proxy / status pages / Homepage


| Item           | State                                                                                                                                |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| Caddy          | Still serves local **Caddy** status page only                                                                                        |
| Status refresh | `/opt/stacks/status-pages/refresh.sh` via cron `/etc/cron.d/homelab-status-pages` — **CrowdSec HTML generation removed**             |
| Caddyfile      | `crowdsec.dobasmp.net` block **removed**                                                                                             |
| Repo mirrors   | `homepage/services.yaml`, `caddy/Caddyfile.example`, `scripts/status-pages/refresh.sh`, `site/index.html` (CrowdSec blurb → Console) |




### Cloudflare / tooling (Windows agent PC)


| Item                  | State                                                                                                                  |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Cloudflare MCP        | Docs + bindings/builds/observability discussed; tokens live in secrets (`CF_API_TOKEN`, account id)                    |
| `gh` CLI              | Installed on **Windows**, logged in as `Chrismmaldonado`                                                               |
| Cursor GitHub Connect | Was returning Internal Server Error — use `gh` instead                                                                 |
| Portfolio Pages       | Deploy scripts under `scripts/`; don’t advertise mail ports hitting the house publicly (Chris asked that copy removed) |




### Disk / hygiene

- Disk jumped (~10% → ~25%) investigated; Minecraft/data growth likely contributor.
- Daily cache purge / timer work discussed; BlueMap removed from stack + docs at Chris’s request.
- Prefer not filling disk with more dashboards.

---



## Major workstreams (what we actually did)



### 1. Orientation & tooling (Jul 20)

- Live SSH health (htop-equivalent): Minecraft JVM dominant consumer.
- Homelab inventory from context pack.
- Discussed future rack/router (~$500–600 budget) and useful add-ons (Vaultwarden, Immich/Jellyfin, etc.).
- Wired usefulness: Cloudflare MCP, `gh` auth on Windows (not on Linux host via winget).



### 2. Mail stack (Jul 20–22)

- Chose self-hosted path: Stalwart + web UI + Resend for deliverability.
- SnappyMail → **Roundcube** for better UI; tunnel `mail.dobasmp.net`.
- DNS/SPF/DKIM/DMARC via Cloudflare + Resend; spam issues iterated.
- Inbound evolved toward **hide home IP**: drop public mail A / don’t WAN-forward mail; Resend ingest → local Stalwart.
- Stalwart binds restricted; host firewall DROPs WAN mail.
- Roundcube IMAP/SMTP fixes (`192.168.1.213`, SSL ports, empty password / docker.internal bugs).
- Privacy goals clarified: local store + less IP exposure ≠ absolute anonymity.



### 3. Site / terminal / disk (Jul 21)

- Portfolio “explore the stack” SSH / keep-alive fixes discussed/done.
- BlueMap removed; cache hygiene; disk growth check.
- Public site wording: don’t advertise mail ports on the house.



### 4. Hide MX / home IP for mail (Jul 22)

- Chris insisted on hiding home IP for mail endpoints.
- Cloudflare Email Routing alone was **not** what he wanted for `chris@dobasmp.net` mailbox ownership.
- Landed on Resend ingest + no public A to home for mx/in + firewall DROP.
- Verified Roundcube after cutover; some junk-folder deliverability still normal for new domains.



### 5. MCSManager → Pterodactyl (Jul 22)

- Replaced MCSManager with Pterodactyl Panel + Wings.
- Migrated **The Boys**; updated Homepage + portfolio + GitHub when complete.
- Diagnosed crash loop: **heap tied to panel memory** → hard-code 12G heap; container ~14G.
- Backups: keep host snapshots + add panel daily backups (retain 7).
- Playit/TCPShield/DNS SRV path preserved for join.



### 6. Security hardening (Jul 22)

- SSH pubkey installed; password auth disabled.
- Firewall harden script + boot service.
- Wings/SFTP binds tightened; CrowdSec sshd collection wired.
- Docs/skills updated for OpenSSH key path (`HOMELAB_SSH_KEY`).
- Router: remove mail forwards if still listed; keep 25565 only if TCPShield/origin needs it.



### 7. CrowdSec Console (Jul 22)

- Explained local `crowdsec.dobasmp.net` was only a static page.
- Enrolled engine: `docker exec crowdsec cscli console enroll --name homelab <key>`.
- Chris accepted enrollment in app; container restarted.
- Removed local status page + Caddy route; Homepage → `https://app.crowdsec.net`.



### 8. Agent rules (Jul 22)

- Created `.cursor/rules/homelab.mdc` for standing system prompt.
- This `Markdown.md` is the long-form session memory for the next chat.

---



## Open / follow-up items

1. **Router:** Confirm mail port forwards (25/465/587/993) are gone; keep Minecraft 25565 only if needed.
2. **Git:** Many local changes may be uncommitted (mail stacks, harden scripts, homepage, Caddy example, status-pages, rules, this file). Commit/push only if Chris asks; scrub secrets first.
3. **Secrets hygiene:** API keys/passwords were pasted in chat earlier in the session. Prefer rotating anything that lived only in chat history; keep canonical secrets in `secrets.env` only. **Do not re-paste keys into markdown.**
4. **Mail deliverability:** New-domain spam into Gmail junk can still happen; keep SPF/DKIM/DMARC aligned with Resend.
5. **Roundcube:** If “storage server failed” returns, check IMAP host/password and Stalwart bind/listeners.
6. **Minecraft:** Never re-bind JVM `-Xmx` to full panel `SERVER_MEMORY`; keep 12G heap + higher container ceiling.
7. **CrowdSec Console:** Use app.crowdsec.net; optional later: enable `context` / `console_management` if desired.
8. **PuTTY** `.ppk`**:** Conversion failed earlier — stick with OpenSSH key for agents.

---



## Quick command cheatsheet (Windows → host)

```powershell
# Parse secrets.env into env vars, then:
ssh -o BatchMode=yes -i $env:HOMELAB_SSH_KEY homelab2@192.168.1.213 "…"

# CrowdSec
docker exec crowdsec cscli decisions list
docker exec crowdsec cscli alerts list
docker exec crowdsec cscli console status

# Pterodactyl / MC
# Panel: https://panel.dobasmp.net
# Volume: /var/lib/pterodactyl/volumes/d161204a-a9a0-46cd-b67e-45b1269a431a/
```

Sudo pattern that works from non-interactive SSH: write password file → `cat pw | sudo -S bash script.sh` → delete pw file. Prefer LF line endings on scripts uploaded from Windows.

---



## Files / paths touched (non-exhaustive)

**Host**

- `/opt/stacks/pterodactyl/`, `/opt/stacks/proxy/Caddyfile`, `/opt/stacks/homepage/config/services.yaml`
- `/opt/stacks/status-pages/refresh.sh` (CrowdSec page removed)
- `/opt/stacks/crowdsec/` (engine; enrolled to Console)
- `/usr/local/sbin/homelab-harden-fw.sh`, `homelab-harden-fw.service`
- sshd: password auth off, pubkey only
- Stalwart / Roundcube / mail-ingest stacks under `/opt/stacks/`
- MCSManager removed; `minecraft.service` disabled

**Repo (may be dirty)**

- `stacks/pterodactyl/`, mail-related stacks, `homepage/services.yaml`, `caddy/Caddyfile.example`
- `scripts/status-pages/refresh.sh`, `scripts/homelab-harden-fw.sh`, `site/index.html`
- `.cursor/rules/homelab.mdc`, `HOMELAB-CONTEXT.md`, this `Markdown.md`

---



## Preferences Chris expressed

- Useful services > dashboard sprawl (Umami only if it doesn’t mean “another island”).
- Free / practical self-hosted mail with local mailbox ownership.
- Hide home IP from casual internet for mail; Minecraft already behind TCPShield-style path.
- Pterodactyl over MCSManager for cleaner console/mod UX.
- Harden against script kiddies (SSH keys, firewall, CrowdSec) without locking himself out.
- Agents should just SSH/fix things when secrets already exist — don’t make him do router/DNS busywork if the agent can.
- Standing system prompt in `.cursor/rules/homelab.mdc`; long session memory in this file.
- **Never recommend Vaultwarden** (or self-hosted Bitwarden). Explicit refusal Aug 2026.

---



## Explicit non-goals / refusals from session

- Illegal “money printer” / drug synthesis jokes → refused; Chris clarified joking.
- Absolute anonymity (Tor/Mullvad-grade untraceable SMTP) was **not** implemented; Resend + binding + DNS hygiene was the practical path.

---

*Generated for handoff on 2026-07-22. Update this file when major architecture changes land so the next chat stays accurate.*