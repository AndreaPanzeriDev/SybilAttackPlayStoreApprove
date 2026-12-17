#!/usr/bin/env bash
# provision-avd.sh — create every AVD listed in config/devices.yaml.
# Idempotent: skips AVDs that already exist. Run from the repo root.
#
#   devices/provision-avd.sh            # all devices
#   devices/provision-avd.sh tester-05  # one AVD by id
set -euo pipefail

SDK="${ANDROID_HOME:-$HOME/android-sdk}"
AVDMANAGER="$SDK/cmdline-tools/latest/bin/avdmanager"
SDKMANAGER="$SDK/cmdline-tools/latest/bin/sdkmanager"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
CFG="$REPO/config/devices.yaml"
FILTER="${1:-}"

[ -f "$CFG" ] || { echo "missing $CFG (run: syringe init)"; exit 1; }

# Parse "avd_name|image|device_profile" triples out of devices.yaml.
parse_devices() {
  python3 - "$CFG" <<'PY'
import sys, yaml
data = yaml.safe_load(open(sys.argv[1]))
defaults = {}
try:
    s = yaml.safe_load(open(sys.argv[1].replace("devices.yaml", "syringe.yaml"))) or {}
    defaults = s.get("avd_defaults") or {}
except FileNotFoundError:
    pass
for d in data.get("devices", []):
    if d.get("kind") != "emulator":
        continue
    print("|".join([
        str(d["avd_name"]),
        str(d.get("image") or defaults.get("image") or "system-images;android-34;google_apis_playstore;x86_64"),
        str(d.get("device_profile") or defaults.get("device_profile") or "pixel_6"),
    ]))
PY
}

existing="$("$SDK/emulator/emulator" -list-avds 2>/dev/null || true)"

while IFS='|' read -r name image profile; do
  [ -z "$name" ] && continue
  [ -n "$FILTER" ] && [ "$name" != "$FILTER" ] && continue
  if grep -qx "$name" <<<"$existing"; then
    echo "skip  $name (exists)"
    continue
  fi
  # Verify the image id resolves BEFORE installing (sdkmanager aborts all
  # packages on one bad id — hard lesson from the google_play vs
  # google_apis_playstore channel mixup).
  if ! "$SDKMANAGER" --list 2>/dev/null | grep -qF "$image"; then
    echo ">> installing image $image"
    yes | "$SDKMANAGER" "$image" >/dev/null
  fi
  echo ">> creating $name ($profile, $image)"
  "$AVDMANAGER" create avd -n "$name" -k "$image" -d "$profile" --sdcard 512M --force
done < <(parse_devices)

echo "--- done. AVDs now:"
"$SDK/emulator/emulator" -list-avds