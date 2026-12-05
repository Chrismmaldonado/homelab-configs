#!/usr/bin/env bash
# Pressure-test forever-off guards + Docker self-heal. Requires root.
set -u
set +e

PASS=0
FAIL=0
pass() { echo "PASS: $*"; PASS=$((PASS + 1)); }
fail() { echo "FAIL: $*"; FAIL=$((FAIL + 1)); }

echo "=== homelab pressure test $(date -Is) ==="

echo
echo "--- 1) Kismet fully removed ---"
if command -v kismet >/dev/null 2>&1 || [ -x /usr/bin/kismet ]; then
  fail "kismet binary still present"
else
  pass "no kismet binary"
fi
if dpkg -l 'kismet*' 2>/dev/null | grep -qE '^ii'; then
  fail "kismet packages still installed"
else
  pass "no kismet packages installed"
fi
if pgrep -f '/usr/bin/kismet' >/dev/null 2>&1; then
  fail "kismet process running"
  pkill -f '/usr/bin/kismet' || true
else
  pass "no kismet process running"
fi

echo
echo "--- 2) OneAgent cannot start (masked) ---"
out=$(systemctl start oneagent.service 2>&1)
rc=$?
if [ "$rc" -ne 0 ] && systemctl is-enabled oneagent.service 2>&1 | grep -qi masked; then
  pass "oneagent start blocked / masked"
else
  # disabled+masked either way
  if systemctl is-active oneagent.service 2>&1 | grep -qi inactive; then
    pass "oneagent inactive after start attempt (rc=$rc)"
  else
    fail "oneagent may be active: $(systemctl is-active oneagent.service 2>&1)"
  fi
fi
if [ -s /etc/ld.so.preload ]; then
  fail "ld.so.preload is non-empty"
else
  pass "ld.so.preload empty"
fi

echo
echo "--- 3) Recover remasks OneAgent if unit file is restored ---"
if [ -L /etc/systemd/system/oneagent.service ] && [ "$(readlink /etc/systemd/system/oneagent.service)" = "/dev/null" ]; then
  pass "oneagent.service is symlink to /dev/null"
else
  fail "oneagent.service mask symlink missing"
fi
cp -a /etc/systemd/system/oneagent.service /tmp/oneagent.service.maskbak 2>/dev/null || true
rm -f /etc/systemd/system/oneagent.service
cat > /etc/systemd/system/oneagent.service <<'EOF'
[Unit]
Description=PROBE ONLY - must be remasked by recover
[Service]
Type=oneshot
ExecStart=/bin/false
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
/opt/stacks/homelab-recover.sh >/tmp/recover-pressure.log 2>&1
if [ -L /etc/systemd/system/oneagent.service ] && [ "$(readlink /etc/systemd/system/oneagent.service)" = "/dev/null" ]; then
  pass "recover remasked oneagent after fake unit drop"
else
  fail "recover did not remask oneagent"
  mv -f /etc/systemd/system/oneagent.service /etc/systemd/system/oneagent.service.disabled-homelab 2>/dev/null || true
  ln -sfn /dev/null /etc/systemd/system/oneagent.service
  systemctl daemon-reload
fi

echo
echo "--- 4) Docker self-heal (stop ntfy, run recover) ---"
if docker inspect ntfy >/dev/null 2>&1; then
  docker stop ntfy >/dev/null
  sleep 1
  st=$(docker inspect -f '{{.State.Status}}' ntfy)
  if [ "$st" != "running" ]; then
    pass "ntfy stopped for heal test (status=$st)"
  else
    fail "could not stop ntfy"
  fi
  /opt/stacks/homelab-recover.sh >>/tmp/recover-pressure.log 2>&1
  sleep 2
  st=$(docker inspect -f '{{.State.Status}}' ntfy)
  if [ "$st" = "running" ]; then
    pass "recover restarted ntfy"
  else
    fail "ntfy still $st after recover"
    docker start ntfy >/dev/null 2>&1 || true
  fi
else
  fail "ntfy container missing — skip heal test"
fi

echo
echo "--- 5) Soft hang watchdog present ---"
if [ -e /dev/watchdog ] || [ -e /dev/watchdog0 ]; then
  pass "/dev/watchdog present (softdog)"
else
  fail "/dev/watchdog missing — hang auto-reboot not armed"
fi
wsec=$(systemctl show -p RuntimeWatchdogUSec --value 2>/dev/null || echo 0)
if [ -n "$wsec" ] && [ "$wsec" != "0" ]; then
  pass "systemd RuntimeWatchdogUSec=$wsec"
else
  fail "systemd RuntimeWatchdog not configured"
fi

echo
echo "--- 6) Heartbeat + recover timer ---"
if systemctl is-active --quiet homelab-recover.timer; then
  pass "homelab-recover.timer active"
else
  fail "homelab-recover.timer not active"
fi
if [ -f /var/lib/homelab-recover/heartbeat ]; then
  pass "heartbeat file exists: $(cat /var/lib/homelab-recover/heartbeat)"
else
  fail "heartbeat file missing"
fi

echo
echo "=== RESULT: $PASS passed, $FAIL failed ==="
[ "$FAIL" -eq 0 ]
