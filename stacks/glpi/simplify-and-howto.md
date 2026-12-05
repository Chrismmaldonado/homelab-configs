# GLPI for Vexrack — simple day-to-day use

## Open it

- LAN: https://glpi.chrismaldonado.net
- Or: http://192.168.1.213:3040
- Login: change `glpi` / `glpi` immediately (top right → Settings / Preferences, or Administration → Users)

## What you care about (ignore the rest)

GLPI looks like ServiceNow. For soft launch you only need:

1. **Assistance → Tickets** — your queue
2. **Open a ticket** — read name/phone/email/issue
3. **Status** — New → Processing (assigned) → Solved → Closed
4. **Followup** — add a note when you call them or finish work
5. **Actors** — assign to yourself (glpi user)

You can ignore Assets, Tools, Management, Administration until MSP retainers start.

## Daily workflow

1. Open **Assistance → Tickets**
2. Filter **Status = New** (or “Not solved”)
3. Click the ticket
4. Set **Assigned to** = you
5. Set **Status** = Processing
6. Do the work
7. Add a **Followup** (“Called customer, drive pulled, $75”)
8. Status → **Solved**, then **Closed** when paid/picked up

## Make the UI calmer

1. **Top right (your user) → Preferences**
   - Language: English
   - Soft layout / compact if offered
2. **Assistance → Tickets → personal view**
   - Show columns: ID, Title, Status, Priority, Date, Requester
   - Hide SLA / validation columns you do not use
3. **Setup → General → Display** (names vary by version)
   - Turn off unused dashboard widgets
4. Do **not** install marketplace plugins yet

## Website tickets → GLPI (email wire)

Already live path: vexrack.com form → FormSubmit → Gmail subject `Vexrack ticket from…`

Finish the collector once:

1. Google Account → App Password for Gmail
2. GLPI → **Setup → Receivers** (or Mail collectors)
3. IMAP `imap.gmail.com`, port 993, SSL, your Gmail + app password
4. Active = Yes
5. Optional: only accept subjects containing `Vexrack ticket`
6. Wait for automatic action / cron (GLPI container already runs cron)

Until that collector exists, website tickets still hit Gmail; they do not auto-create in GLPI.

## Pressure test result (2026-11-23)

API created **Ticket #1**: `PRESSURE TEST Vexrack ticket from Test User…`  
You should see it under Assistance → Tickets. Safe to close.
