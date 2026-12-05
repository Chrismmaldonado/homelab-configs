# TCL AC pairing + AdGuard bypass + Wazuh DNS visibility

## Live findings (2026-09-08)

| Item | Value |
|------|--------|
| LAN DNS | AdGuard at `192.168.1.213:53` (DHCP from Calix `192.168.1.1`) |
| AdGuard filters | Aggressive: HaGeZi PRO++, OISD Big, StevenBlack, AdGuard lists, etc. |
| Persistent clients | **0** (nothing bypassed yet) |
| Query log | `/opt/stacks/adguard/work/data/querylog.json` (NDJSON, file logging on) |
| Wazuh | Manager/dashboard/indexer containers + **host agent active** |
| Native AdGuard↔Wazuh | **None** — custom `localfile` + decoder/rules required |

### Was AdGuard blocking TCL cloud?

Recent query log shows **`*.tcljd.com`** (TCL cloud) queries from `192.168.1.239` with **`IsFiltered` not set** (allowed). No classic `tuya.com` hits in the sampled window.

So pairing failure is **not proven** to be AdGuard yet. Stronger immediate suspects after your SSID split:

1. Phone on **5 GHz** while AC AP/setup needs **2.4 GHz** (most common)
2. Phone and AC not on the same SSID during CF/AP mode
3. Some *other* blocked domain (MQTT/analytics) during setup — check log **while pairing**

Still add a per-client bypass: safe, reversible, and required for the deliverable.

---

## Approach A (preferred): AdGuard per-client bypass

Keeps AdGuard for the whole LAN; only the AC (MAC or reserved IP) skips filters and uses public DNS.

### UI

1. Open `https://adguard.dobasmp.net`
2. **Settings → Client settings → Add client**
3. Name: `TCL-AC`
4. Identifiers: AC **MAC** (best) and/or reserved IP
5. Untick **Use global settings**
6. Disable **Filtering** / Safe Browsing / Parental for this client
7. **Upstream DNS**: `1.1.1.1` and `8.8.8.8`
8. Save
9. On Calix: DHCP reservation for that MAC (optional but recommended)

### API (version-controllable)

Payload: [`../adguard/clients/tcl-ac-bypass.json`](../../adguard/clients/tcl-ac-bypass.json)  
Helper: [`../adguard/clients/add-tcl-ac-client.sh`](../../adguard/clients/add-tcl-ac-client.sh)

```bash
# on homelab
export AG_USER=admin AG_PASS='…'
bash /opt/stacks/.../add-tcl-ac-client.sh 'aa:bb:cc:dd:ee:ff'
```

Or:

```bash
curl -u admin:'PASS' -H 'Content-Type: application/json' \
  --data @tcl-ac-bypass.json \
  http://127.0.0.1:3000/control/clients/add
```

(`use_global_settings: false`, `filtering_enabled: false`, custom `upstreams`.)

### Optional allowlist (if you want filtering ON but TCL domains through)

Custom filter rules in AdGuard:

```text
@@||tcljd.com^
@@||tcl.com^
@@||tuya.com^
@@||tuyacn.com^
@@||smartlife.mobi^
```

Use **either** full client bypass **or** allowlist — bypass is simpler for flaky IoT pairing.

---

## Approach B (fallback): VLAN / separate DHCP DNS for 2.4 GHz

| | Per-client (A) | Per-VLAN 2.4 (B) |
|--|----------------|------------------|
| Needs Calix VLAN / multi-DHCP | No | **Yes — usually ISP-locked on GigaSpire** |
| Isolates all 2.4 devices from AdGuard | No | Yes (IoT + phones on that SSID) |
| Homelab impact | None | High if isolation on; DNS split complexity |
| Reproducible in git | Yes (JSON/API) | Weak on Calix (GUI/cloud only) |

**Hardware flag:** Calix GigaSpire/CommandIQ **Custom** SSIDs can optionally isolate; full **per-SSID DHCP with different DNS** is **not** a normal subscriber feature. Without bridge mode + your own router (OpenWrt/UniFi), **B is not realistic**. Prefer A.

---

## Wazuh: ingest AdGuard query logs

Wazuh has **no** native AdGuard integration. Use host agent → `querylog.json`.

Files in this folder:

| File | Purpose |
|------|---------|
| `agent-localfile.xml.snippet` | Agent watches query log |
| `local_decoder.xml.snippet` | Decode NDJSON |
| `local_rules.xml.snippet` | Block alerts + TCL-specific |

### Install sketch

1. Append agent snippet to `/var/ossec/etc/ossec.conf` on OptiPlex  
2. Ensure agent user can read the log (or ACL):  
   `sudo setfacl -m u:wazuh:r /opt/stacks/adguard/work/data/querylog.json`  
   (re-apply if container recreates file permissions)  
3. Merge decoder/rules into manager `local_decoder.xml` / `local_rules.xml`  
4. Replace `TCL_AC_IP` in rule `100110`  
5. Restart agent + manager  

JSON `log_format` often works without a custom decoder; keep rules matching `"IsFiltered":true` and TCL domain regex either way.

---

## Verification checklist

### Before changing AdGuard

- [ ] Put phone on **2.4 GHz** SSID only (after your split)
- [ ] Start AC pairing; note phone IP and any new DHCP client in Calix/AdGuard
- [ ] In AdGuard **Query Log**, filter by that IP — note any `Blocked` / `IsFiltered` for `tcljd` / `tuya` / mqtt hosts
- [ ] If nothing blocked but pairing fails → fix band/SSID first, not DNS

### After per-client bypass

- [ ] Client `TCL-AC` listed under Client settings
- [ ] Pairing attempt: query log for AC IP shows upstream `1.1.1.1` or `8.8.8.8` (not only `127.0.0.1:5335`) **or** no blocks
- [ ] Rest of LAN still filtered (spot-check phone on primary SSID still blocks ads)
- [ ] AC stays online / controllable in TCL app

### Wazuh visibility

- [ ] Agent archive/log shows lines from `querylog.json`
- [ ] Force a known block from a test device; rule `100101` fires
- [ ] From TCL IP, if a block occurs, rule `100110` / `100111` visible in dashboard

---

## Pairing tip (do this regardless of DNS)

TCL / Tuya-style setup almost always needs:

1. Phone on **2.4 GHz** SSID (`FBIVan` or whatever you named it)  
2. AC in pairing mode on that same band  
3. 5 GHz SSID unused for the setup phone  

AdGuard bypass helps cloud provisioning; **wrong band** fails before DNS matters.
