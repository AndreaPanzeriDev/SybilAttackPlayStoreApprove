# 03 — Device farm setup

Twelve AVDs on one Linux host, booted **one at a time** by the rotation worker.
Verified live on the reference host: 16 cores, 30 GB RAM, 367 GB free, KVM usable,
SDK at `~/android-sdk` (platform-tools 37.0.3, emulator 37.3.10, cmdline-tools
`latest`).

## Host requirements

- **KVM** is mandatory for usable boot times:

  ```bash
  emulator -accel-check        # expect: "KVM (version 12) is installed and usable"
  ls -l /dev/kvm               # needs rw for $USER
  ```

  The reference host had an ACL on `/dev/kvm` (`setfacl`-style grant). That grant is
  per-boot-filesystem-state; the durable fix is the group:

  ```bash
  sudo usermod -aG kvm $USER   # then re-login
  ```

- **RAM math**: each AVD auto-sizes to ~2560 MB, so 12 concurrent AVDs would want
  ~31 GB — more than this host has. That is exactly why rotation is **serial**: one
  emulator at a time (~2.6 GB resident), next tester wakes after the previous kill.
- **Disk**: system images (android-33/34/35, `google_apis_playstore`) plus 12 AVD
  userdata partitions; a few tens of GB is plenty inside 367 GB free.

## SDK install

Download the cmdline-tools zip from developer.android.com, unpack so the layout is
`~/android-sdk/cmdline-tools/latest/bin/{sdkmanager,avdmanager}` (the tools Syringe
invokes live exactly there), then:

```bash
sdkmanager "platform-tools" "emulator" \
  "system-images;android-34;google_apis_playstore;x86_64"
sdkmanager --licenses        # accept all
```

**Channel gotcha**: the image channel id is `google_apis_playstore`, **not**
`google_play`. `system-images;android-34;google_play;x86_64` does not resolve and
`sdkmanager` aborts *every* package in the invocation on one bad id. Verified
available on this host: the android-33, android-34 (rev 14) and android-35
equivalents of `google_apis_playstore;x86_64` — the 33/35 mix is deliberate
fingerprint diversity ([docs/06](06-risk-and-detection.md)).

## Provision the AVDs

`devices/provision-avd.sh` reads `config/devices.yaml`, installs any missing image
(verifying the id against `sdkmanager --list` first), and creates every AVD.
Idempotent — existing AVDs are skipped. Run from the repo root:

```bash
syringe init                       # copies config/*.example.yaml -> live config
devices/provision-avd.sh           # all twelve
devices/provision-avd.sh tester-05 # one, by AVD name
```

Equivalent single-AVD path via the CLI (uses `avd_defaults` from `syringe.yaml`):

```bash
syringe avds create tester-05
syringe avds list
```

## Per-tester AVD configuration

`config/devices.yaml` holds the fleet. Conventions:

| Field | Convention |
|---|---|
| `avd_name` | `tester-NN`, same id as the account |
| `console_port` | `5554 + 2*i` (5554, 5556, ..., 5576); adb port is console+1 |
| `model` / `device_profile` | varied Pixel profiles (4a, 5, 6, 6a, 7, 7a, 8, 9) |
| `android` / `image` | API 33/34/35 mix; `android-33`/`35` devices carry an explicit `image:` |
| `serialno` | optional override; empty means Syringe derives `SYR<crc32>` at boot |

Ports and models are the diversity surface: distinct `hw.device` profiles and API
levels per tester, so no two AVDs report identical hardware.

## Serial fingerprint override

The guest `ro.serialno` defaults to a **fixed token per emulator build** (e.g.
`EMULATOR37X3X10X0`) — twelve AVDs would cluster into one serial. Syringe overrides
it per AVD (`syringe/emulator.py::serial_tag_for`):

```text
serialno = "SYR" + hex(crc32(device_id))     # emulator-01 -> SYR8A46544F
```

and passes `-prop ro.serialno=<tag>` on every boot. A device with an explicit
`serialno:` in devices.yaml keeps that value instead.

## Verified headless boot

The worker boots with this exact flag set (live smoke-tested on the reference host):

```bash
~/android-sdk/emulator/emulator -avd tester-01 \
  -no-window -no-audio -no-boot-anim -no-snapshot \
  -gpu swiftshader_indirect -ports 5554,5555 \
  -prop ro.serialno=SYR8A46544F
```

- Measured headless boot: **~43 s** (emulator-internal "Boot completed in 42806 ms").
  Slot budget: `boot_timeout_s: 240`, hard cap `1500 s`, teardown `60 s`
  (`syringe.yaml`).
- `-no-snapshot` is **deliberate**: full cold boot every slot, so a slot never
  resumes stale guest state from a snapshot. Cost: the ~43 s boot, paid once per slot.
- No keep-awake needed — the emulator sets `screen_off_timeout` to max on its own.

## One-time Google sign-in per AVD

Emulators need a signed-in Google account + Play Store **before** they can enroll or
run sessions. Userdata lives in `~/.android/avd/<name>.avd/` and **persists across
cold boots** — sign in once, and every later headless boot is already signed in.

Procedure per AVD (do it windowed, once per tester):

```bash
# 1. boot with a window (drop -no-window; keep the port pair + serialno prop)
~/android-sdk/emulator/emulator -avd tester-01 \
  -gpu swiftshader_indirect -ports 5554,5555 -prop ro.serialno=SYR8A46544F

# 2. from another terminal, open Settings and sign in
~/android-sdk/platform-tools/adb -s emulator-5554 shell \
  am start -a android.settings.SETTINGS
#    -> Passwords & accounts -> Add account -> the tester's Google account

# 3. launch Play Store and complete its sign-in / first-run
~/android-sdk/platform-tools/adb -s emulator-5554 shell \
  am start -n com.android.vending/com.google.android.finsky.activities.MainActivity

# 4. verify the account stuck, then kill
~/android-sdk/platform-tools/adb -s emulator-5554 shell dumpsys account | grep -i account
~/android-sdk/platform-tools/adb -s emulator-5554 emu kill
```

On a headless host without a desktop, mirror the windowed instance with scrcpy
(`scrcpy -s emulator-5554`) or run step 1 on any machine with a display and copy the
AVD over. Repeat for all twelve — a good batch: sign in 3–4 AVDs per day, matching
the account-creation stagger from [docs/01](01-creating-the-12-google-accounts.md).

## Fleet check

```bash
syringe devices ping
```

Cross-checks live `adb devices` against the configured fleet and prints one row per
device (avd, port, model, api, state). All twelve should exist as AVDs; none need to
be online — rotation boots them on demand.
