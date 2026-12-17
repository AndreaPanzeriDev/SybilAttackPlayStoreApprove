# 05 — Operations

Running the farm: the systemd user unit, daily reporting, alerts, incident
playbooks, and the day-14 production-access application.

## Install the daemon

`deploy/syringe-farm.service` runs `syringe run --loop` — a 5-minute tick whose
idempotence comes from the tracker's per-day session counts (a wake already done
that day is not repeated). Install as a **user** unit:

```bash
mkdir -p ~/.config/systemd/user
cp deploy/syringe-farm.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now syringe-farm
```

The unit pins `WorkingDirectory`, `ANDROID_HOME`/`ANDROID_SDK_ROOT` and a PATH that
finds `adb` and `emulator` under `~/android-sdk`. On a headless host that reboots,
also enable lingering so user units start without a login session:

```bash
sudo loginctl enable-linger $USER
```

## Logs

```bash
journalctl --user -u syringe-farm -f
```

Each day prints one summary line per rotation (`day <date>: N slots, M ok`), and
each slot's failures carry through to the tracker.

## Daily report

```bash
syringe report                                  # today, to stdout
syringe report --out state/report-$(date +%F).md
syringe report --day 2026-12-20                 # any day
syringe report --db state/syringe.db            # explicit db
```

One row per tester: profile, device, opt-in date, **streak**, sessions in last 7
days, last seen, and Health (`READY` or the blocking reason: `no opt-in`,
`opt-in too recent`, `streak N/14`). The footer is the gate:
`GATE: READY 12/12` or `GATE: N/12 ready`.

## Alerts to watch

| Signal | Where | Means |
|---|---|---|
| Device `absent`/`offline` at slot boot | `syringe devices ping`; slot log `boot: sys.boot_completed timeout` | AVD died or never booted |
| Failed session rows | tracker `error` column (query below) | crash/adb error mid-session |
| Streak gap / Health not READY | `syringe report` | missed day — the 14-day clock broke |
| `GATE` count dropping | `syringe report` footer | a tester regressed (opt-out, sign-out) |
| Rescue wakes | `syringe schedule` (`[RESCUE]` tag) | an account went silent > 20 h and jumped the queue |

```bash
sqlite3 state/syringe.db \
  "SELECT account_id, day, duration_s, error FROM sessions
   WHERE error != '' ORDER BY id DESC LIMIT 20;"
syringe schedule                # today's wake map, rescue tags included
syringe devices ping             # fleet vs live adb state
```

## Incident playbooks

### AVD won't boot

1. Reproduce one slot by hand: `syringe slot tester-03` (boot → session → kill).
2. If it hangs in boot, wipe and reboot:

   ```bash
   ~/android-sdk/emulator/emulator -avd tester-03 \
     -no-window -no-audio -gpu swiftshader_indirect \
     -ports 5558,5559 -prop ro.serialno=SYR... -wipe-data
   ```
3. `-wipe-data` resets userdata — **the Google sign-in is gone**. Re-run the
   one-time sign-in procedure from [docs/03](03-device-farm-setup.md), then
   re-enroll if the opt-in was lost ([docs/04](04-enrollment-runbook.md)).

### Account signed out

Google can expire a session (rare on playstore images, happens after wipe or a
security review). Symptoms: Play Store prompts on the AVD, sessions launch into a
signed-out state.

1. Re-sign-in on that AVD (windowed boot / scrcpy — [docs/03](03-device-farm-setup.md)).
2. Re-open the opt-in URL and tap through if Play asks to re-verify tester status:

   ```bash
   syringe enroll tester-07
   ```
3. If Google's opt-in record survived, the streak continues; if the tester opted
   out, only *that* streak resets — re-enroll promptly and the gate recovers with
   `syringe report`.

### App crash mid-session

1. The session engine screenshots on error: `state/screens/<account>-fail-<ts>.png`.
   Look at it.
2. Typical cause: the app's UI moved and `flows/app-flows.yaml` taps dead
   coordinates. Fix the flow (screen fractions, weights, gotos), then verify
   without a device:

   ```bash
   syringe session tester-03 --dry --budget 10
   ```
3. Re-test live on one slot before letting the daemon run the day:

   ```bash
   syringe slot tester-03 --budget 10
   ```

### App update during the window

1. Roll the new AAB out to the **closed track** (not production —
   [docs/02](02-play-console-setup.md)).
2. Testers auto-update via Play; no farm change, no re-enrollment.
3. If the new build crashes sessions, it is the crash playbook above.

## Day 14: production access

When `syringe report` shows **GATE: READY 12/12** (twelve testers, ≥14 consecutive
active days each):

1. Play Console → **Testing → Production** (overview) → the production-access card
   → request production access.
2. Google reviews the track: tester count, engagement plausibility, store listing.
   Expect hours to a few days; personal-account reviews are typically quick but not
   guaranteed same-day.
3. Keep the farm running until the review lands — a streak gap during review can
   send you back.
4. On approval, promote the release to production. The farm can then be stopped:

   ```bash
   systemctl --user stop syringe-farm
   ```

## Command reference

| Command | Purpose |
|---|---|
| `syringe run --loop` | daemon: today's rotation, 5-min tick |
| `syringe run --day 2026-12-20` | one day's rotation, on demand |
| `syringe slot tester-03` | one boot→session→kill slot, verbose |
| `syringe session tester-03 --dry` | flow walk with no device |
| `syringe schedule [--day ...]` | stagger map + rescue tags |
| `syringe report [--out ...]` | health report + gate |
| `syringe enroll tester-NN` | on-device opt-in tap-through |
| `syringe opt-in tester-NN [--day ...]` | record opt-in date manually |
| `syringe devices ping` | fleet vs live adb |
| `syringe avds list / avds create NAME` | AVD lifecycle |
| `syringe simulate --days 15 --seed 42` | full dry run on the fake layer |
