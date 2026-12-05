#!/bin/sh
# Xvfb + window manager + VNC + noVNC so a human can sign in visually once.
rm -f /tmp/.X99-lock /tmp/.X11-unix/X99 2>/dev/null
Xvfb :99 -screen 0 1280x900x24 &
sleep 1
DISPLAY=:99 fluxbox >/dev/null 2>&1 &
x11vnc -display :99 -forever -nopw -quiet >/dev/null 2>&1 &
websockify --web /usr/share/novnc 7900 localhost:5900 >/dev/null 2>&1 &
exec python3 -u texter.py
