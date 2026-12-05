# GLPI (Vexrack ticketing)

Self-hosted ITSM for customer tickets, history, and later assets. Closest free ServiceNow-shaped stack for the homelab.

## URLs

- **Customer portal (public):** `https://support.vexrack.com`  
  Cloudflare Tunnel `homelab-webmail` → `127.0.0.1:3040`. Self-Service users see only their tickets and **public** follow-ups.
- **LAN admin shortcut:** `https://glpi.chrismaldonado.net` (AdGuard rewrite → `192.168.1.213`) still works for you on the home network, but redirects/links use the public `url_base`.
- Host only: `http://127.0.0.1:3040` (debug only)

`url_base` in the DB must stay `https://support.vexrack.com`. If it drifts to `http://localhost` or the old LAN hostname, fix with `bash /opt/stacks/glpi/fix-url-base.sh` (or the copy under this folder).

Site contact forms still reach GLPI via the LAN **ticket-ingest** bridge (`POST https://ingest.chrismaldonado.net/ticket` → `127.0.0.1:3041` → GLPI API). Do not expose admin habits on weak passwords; demo users `post-only` / `tech` should stay disabled.

## Customer portal workflow (they create the account)

Do **not** invent passwords or email credentials.

1. Customer creates their own account at **https://vexrack.com/portal** (they choose username + password).
2. They sign in at **https://support.vexrack.com**.
3. They tell you their username (or you match by email/phone).
4. In GLPI: open their ticket → Actors → add them as **Requester**. **This is what makes their notes appear.** Signup alone does not attach a ticket.
5. Keep bench notes **private** (`is_private=1`). Write the closeout summary as a **public** follow-up (`is_private=0`).
6. Text them only the portal link: `Your notes: https://support.vexrack.com` (no password in the message).
7. **Closeout checklist, every ticket, no exceptions:**
   - Public closeout note posted before status changes (portal never looks empty).
   - Payment recorded (amount, method, date) in a private note.
   - Status to 5 (solved), confirm customer is satisfied, then 6 (closed).
   - **Review email is automatic:** `close-notifier` emails from `contact@vexrack.com` the first time status hits Solved or Closed. It uses the requester email if present, otherwise the first customer email found in the ticket title/description/notes. **No portal account required.** Put `Email: name@example.com` in the ticket when you create Voice/text leads. Manual text ask is optional when there is still no email. Real customers only (never friends/family; Google removes those).
   - **Pickup ready email is automatic:** set category to **Ready for Pickup**. `pickup-notifier` emails once from `contact@` using the same email scrape rules. No Google Voice. Old `pickup-texter` is retired.
   - Two job photos saved before/after when the customer allows it.

**Visibility rule (pressure-tested 2026-11-29):** Self-Service requester can open their ticket and retrieve public ITIL followups only. Private followups are not returned to that session.

Signup API path (Worker → ingest): `POST /api/portal/register` → `https://ingest.chrismaldonado.net/ticket/register`.

## Install / refresh

From the Windows repo machine (or on-box as root):

```bash
# on homelab
sudo bash /opt/stacks/glpi/host-install-glpi.sh
```

Or copy this folder to `/opt/stacks/glpi`, create `.env` from `.env.example`, then run the install script.

## First login (admin)

1. Open `https://support.vexrack.com` (or LAN hostname).
2. Admin account: `glpi` (password in your password manager / secrets, not this repo).
3. Turn on 2FA if available.

## Wire Vexrack.com tickets (live path)

Flow: form → `POST /api/ticket` (Worker) → `https://ingest.chrismaldonado.net/ticket` →
`glpi-ticket-ingest` on `127.0.0.1:3041` → GLPI REST `Ticket` create.

Service files: `stacks/glpi/ticket-ingest/` (env in `ticket-ingest/.env`, not committed).
Caddy routes `/ticket*` on `ingest.chrismaldonado.net` to port 3041 (LAN/AdGuard).
Cloudflare Tunnel `homelab-webmail` also path-routes `/ticket*` → `127.0.0.1:3041`
(and the rest of ingest → visitor-intel `:8787`) so the Worker reaches GLPI from the WAN.
Worker bindings: `GLPI_TICKET_URL`, `GLPI_TICKET_TOKEN` (matches `INGEST_TOKEN`).

Bring-up after host copy:

```bash
cd /opt/stacks/glpi
docker compose up -d --build ticket-ingest
docker exec caddy caddy reload --config /etc/caddy/Caddyfile
```

FormSubmit still emails `contact@` as a parallel notify. Mail collector is optional backup only.

## Default urgency / impact / priority

New tickets default to **Low** (value `2`) for urgency, impact, and priority:

- Default ticket template predefined fields (`num` 10 / 11 / 3)
- `Ticket.php` `getDefaultValues()` patched via `patch-ticket-defaults.sh` (re-run after GLPI image upgrades)
- `ticket-ingest` creates tickets with `urgency` / `impact` / `priority` = `2`

## Ticket hygiene template (Create ticket)

Entity default template is **Default** (id 1). Description (`num` 21) prefills:

Name, Phone, Email, Town / address, Source, Issue, Scheduled, Transport, Quote #, Work Auth, Next step.

Fill what you know. Keep the `Email:` line so close-notifier can scrape it. Website tickets already arrive structured from ingest.

## Backups

Back up Docker volumes `glpi_glpi_data` and `glpi_db_data` (or project-named equivalents) with your normal stack backup job.
