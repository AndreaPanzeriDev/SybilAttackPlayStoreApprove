# 04 — Enrollment runbook

Enrollment = each tester account opts into the closed track **on its own AVD**, via
the Play opt-in page. This is the step that starts the 14-day clock per tester.

Prerequisites:

- Closed track **published** and the opt-in link live
  (`https://play.google.com/apps/testing/<package>`) — [docs/02](02-play-console-setup.md).
- All twelve tester emails added in the console tester list.
- Each AVD provisioned and **signed into its Google account** —
  [docs/03](03-device-farm-setup.md).
- `config/syringe.yaml` carries the real `package:` (and the accounts/devices YAMLs
  are filled in).

## Spread enrollments over a day

Do not tap "Become a tester" twelve times within an hour from one host — the opt-in
events themselves are a correlation surface. Schedule like the accounts are humans:

- 3–4 enrollments in the morning, the rest through the afternoon/evening.
- Ideally across a couple of days, respecting the same profile windows the tester
  will later wake on (a `commuter` tester enrolling at 03:00 is odd).
- Between enrollments, give each AVD at least a normal slot of life (a session or
  two — the farm daemon does this automatically once installed).

## `syringe enroll tester-NN` — what it does

```bash
syringe enroll tester-01                          # uses cfg.package
syringe enroll tester-05 --package com.real.app   # override per call
syringe enroll tester-05 --poll 300 --record-day 2026-12-18
```

Step-by-step (implemented in `syringe/enroll.py`, invoked on `emulator-<port>`):

1. Resolve the tester's device, build the opt-in URL from `opt_in_url_template`.
2. `am start -a android.intent.action.VIEW -d '<url>'` — the page opens in Play
   Store / browser on-device; sleep 6 s for load.
3. `uiautomator dump` of the window; regex-search for a node matching
   **"Become a tester"** (also `diventa un tester`, locale variants).
4. Tap the button's center; sleep 4 s. If no button is found, it prints
   `no button found - confirm 'Become a tester' manually, then re-verify` and the
   manual fallback below takes over.
5. **Poll `pm path <package>`** every 5 s up to `--poll` seconds (default 180):
   Play downloads and installs the app *for that tester* — this is what proves the
   opt-in registered.
6. On success, record the opt-in date in the tracker (`record_opt_in`), today unless
   `--record-day` overrides it.

Output ends with `installed=True ... verified via pm path` and
`opt-in recorded for <date>` — that is the green light.

## Manual adb fallback

If `syringe enroll` finds no button, or you want to watch it happen:

```bash
ADB=~/android-sdk/platform-tools/adb
SER=emulator-5554                       # console port of the tester's device

# 1. open the opt-in page on-device
$ADB -s $SER shell am start -a android.intent.action.VIEW \
  -d 'https://play.google.com/apps/testing/com.real.app'

# 2. dump the screen, find the button bounds
$ADB -s $SER shell uiautomator dump /sdcard/window_dump.xml >/dev/null
$ADB -s $SER exec-out cat /sdcard/window_dump.xml | tr '>' '>\n' | grep -i tester
#    -> node with bounds='[x1,y1][x2,y2]'; center = tap target

# 3. tap it (center of the bounds)
$ADB -s $SER shell input tap <cx> <cy>

# 4. let Play install, then verify
$ADB -s $SER shell pm path com.real.app
#    -> package:/data/app/... base.apk  == installed
```

## Record the opt-in date

`enroll` records it automatically when `pm path` verifies. Manual paths:

```bash
syringe opt-in tester-05                        # today
syringe opt-in tester-05 --day 2026-12-18       # explicit date
```

Use this when you tapped through by hand, or when Google's own record differs from
the machine record and you want the tracker to match reality. The streak
(`tracker.streak`) floors at this date.

## Verification checklist

- [ ] Play Console → Testing → the track's tester list shows **12/12 opted in**
      ([docs/02](02-play-console-setup.md)).
- [ ] `syringe report` lists an opt-in date for all twelve, Health column not
      `no opt-in`:

      ```bash
      syringe report
      ```
- [ ] `pm path <package>` returns a path on every AVD (each has the app installed):

      ```bash
      for p in 5554 5556 5558 5560 5562 5564 5566 5568 5570 5572 5574 5576; do
        ~/android-sdk/platform-tools/adb -s emulator-$p shell pm path com.real.app | head -1
      done
      ```
- [ ] `syringe schedule` shows a sensible wake map — the stagger engine now owns
      the daily rhythm ([docs/05](05-operations.md)).

## After enrollment

Install the systemd unit ([docs/05](05-operations.md)) and the farm takes over:
staggered wakes, humanized sessions, streak tracking. From here the only recurring
operator task is the daily `syringe report` glance.
