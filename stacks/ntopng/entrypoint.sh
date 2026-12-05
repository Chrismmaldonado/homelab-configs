#!/bin/bash
# Legacy entrypoint. Prefer compose command: ntopng -i enp0s31f6 -w 127.0.0.1:3009 --community
exec ntopng -i enp0s31f6 -w 127.0.0.1:3009 --community
