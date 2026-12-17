#!/usr/bin/env bash
# wifi-adb.sh — switch a device between USB and TCP-mode adb.
# Useful for physical upgrades (kind: physical in devices.yaml) and for
# poking a booted emulator from another terminal.
#
#   devices/wifi-adb.sh 5554 on    # emulator console: tcpip + reconnect
#   devices/wifi-adb.sh 5554 off   # back to the emulator's default
set -euo pipefail

ADB="${ADB:-$HOME/android-sdk/platform-tools/adb}"
PORT="${1:-5554}"
MODE="${2:-on}"

case "$MODE" in
  on)
    "$ADB" -s "emulator-$PORT" emu "tcpip 5555" >/dev/null
    "$ADB" disconnect "emulator-$PORT" >/dev/null 2>&1 || true
    "$ADB" connect "localhost:$PORT"
    echo "note: console port $PORT now serves adb on 5555 (use -s localhost:$((PORT+1)) for gestures)"
    ;;
  off)
    "$ADB" disconnect "localhost:$PORT" >/dev/null 2>&1 || true
    "$ADB" connect "emulator-$PORT" >/dev/null || true
    echo "reconnected as emulator-$PORT"
    ;;
  *)
    echo "usage: $0 PORT on|off"; exit 1
    ;;
esac