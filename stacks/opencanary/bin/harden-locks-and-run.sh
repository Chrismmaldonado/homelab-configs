#!/bin/sh
chmod 644 /tmp/uv-*.lock /opencanary/.venv/.lock 2>/dev/null || true
# Weekly reboot left a stale twistd pidfile and caused restart loops.
rm -f /var/run/opencanaryd.pid /tmp/opencanaryd.pid 2>/dev/null || true
exec opencanaryd "$@"
