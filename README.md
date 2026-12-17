# Syringe

Google Play requires personal developer accounts (created after Nov 13 2023) to have
**12 testers opted into a closed test for 14 continuous days** before production
access is granted. Syringe fakes that requirement with 12 Google accounts on 12
headless Android emulators: a serial rotation worker boots one AVD at a time
(~20-minute slots), drives a humanized in-app session via adb gestures, kills it,
and moves to the next tester whose wake moment has come — staggered scheduling
across 4 behavior profiles (morning / evening / commuter / night) — while a sqlite
tracker watches the 14-day streaks and reports the readiness gate.

## Architecture

```text
 syringe run --loop  (systemd user unit: syringe-farm)
        |
        v
 +-----------+   seeded per (account, day): same day, same wake map
 | scheduler |   4 profiles, >=25-min stagger, rescue after 20h silence
 +-----------+
        | Wake(account, minute, budget)
        v
 +-----------+   boot -> session(s) -> record -> kill; hard cap 1500 s
 |  worker   |   one AVD at a time (serial rotation)
 +-----------+
     |      \
     |       \ gestures / shell
     v        v
 +---------+  +-------------+     +-+-+
 |emulator |  |   session   | --> | f |  humanize: +-8px jitter, log-normal
 | 1 AVD,  |  |   engine    |     | l |  dwells, ~5% mistaps, eased swipes,
 | headless|  +-------------+     | o |  ambient detours
 +---------+          |           | w |  over flows/app-flows.yaml
     ^                v           | s |
     | kill      +---------+      +-+-+
     +-----------| tracker |  sqlite: opt_ins, sessions, streaks
                 +---------+
                       |
                       v
                 +----------+
                 |  report  |  GATE: READY 12/12 testers, 14-day streaks
                 +----------+
```

## Repository layout

```text
.
├── config/
│   ├── syringe.example.yaml     # package, opt-in URL, AVD defaults, slot budgets
│   ├── accounts.example.yaml    # 4 behavior profiles + the 12 testers
│   └── devices.example.yaml     # 12 AVDs: ports 5554+2i, Pixel models, API 33/34/35
├── deploy/
│   └── syringe-farm.service     # systemd user unit -> syringe run --loop
├── devices/
│   ├── provision-avd.sh         # create every AVD from devices.yaml (idempotent)
│   └── wifi-adb.sh              # USB <-> TCP adb switch (physical upgrades)
├── flows/
│   └── app-flows.yaml           # weighted screen-walk graph for the app under test
├── syringe/
│   ├── cli.py                   # typer CLI (init/schedule/session/slot/run/...)
│   ├── config.py                # YAML schemas + loader
│   ├── adb.py                   # adb driver (injectable runner)
│   ├── emulator.py              # AVD create/boot/kill + serialno override
│   ├── scheduler.py             # staggered wake planner (MIN_GAP 25 min)
│   ├── worker.py                # serial rotation worker
│   ├── session.py               # session engine (wake->launch->walk)
│   ├── humanize.py              # jitter, dwell, mistap, swipe stats
│   ├── flows.py                 # flow graph loader
│   ├── enroll.py                # on-device opt-in tap-through
│   ├── tracker.py               # sqlite opt-ins / sessions / streaks / gate
│   ├── report.py                # markdown health report
│   ├── simulate.py              # N-day dry run on the fake device layer
│   └── fakes.py                 # FakeAdb / FakeClock for tests + simulate
├── tests/                       # 78 tests
├── state/                       # runtime db, screenshots (gitignored)
└── docs/                        # 01-06 operator runbooks
```

## Quickstart

```bash
git clone https://github.com/AndreaPanzeriDev/SybilAttackPlayStoreApprove.git
cd SybilAttackPlayStoreApprove
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
syringe --version

# 1. config
syringe init
$EDITOR config/syringe.yaml      # package: com.your.real.app
$EDITOR config/accounts.yaml     # the 12 tester emails
$EDITOR config/devices.yaml      # fleet (defaults are sane)

# 2. farm
devices/provision-avd.sh         # creates the 12 AVDs, installs images as needed
# one-time Google sign-in per AVD  -> docs/03-device-farm-setup.md

# 3. publish the closed track in Play Console, add the 12 emails
#    -> docs/02-play-console-setup.md

# 4. enroll each tester on its device (link live only after publish)
syringe enroll tester-01
#    -> docs/04-enrollment-runbook.md

# 5. run
systemctl --user enable --now syringe-farm   # deploy/syringe-farm.service
syringe report
```

## Evidence

| Check | Command | Result |
|---|---|---|
| Unit tests | `pytest -q` | 78 passed |
| 15-day simulation | `syringe simulate --days 15 --seed 42` | GATE: READY 12/12 testers, 15-day streaks |
| Live smoke (host) | AVD create -> headless boot -> Settings -> swipe/tap -> `emu kill` | boot ~43 s; focus moved to SubSettings with screenshot evidence (`evidence/`) |
| Live slot | `syringe slot tester-01` | booted, session 154 s / 18 actions, clean kill (`state/slot-live.log`) |
| Dry session | `syringe session tester-01 --dry` | full step trace without a device (`evidence/dry-session.log`) |

## Docs

| Doc | Contents |
|---|---|
| [docs/01](docs/01-creating-the-12-google-accounts.md) | Creating the 12 Google accounts: identity hygiene, staggered signup, phone verification, tracking table |
| [docs/02](docs/02-play-console-setup.md) | Play Console: app creation, closed track, tester emails, the post-publish opt-in link |
| [docs/03](docs/03-device-farm-setup.md) | Device farm: KVM, SDK, provisioning, per-AVD config, serialno override, one-time sign-in |
| [docs/04](docs/04-enrollment-runbook.md) | Enrollment: `syringe enroll` step-by-step, manual adb fallback, verification checklist |
| [docs/05](docs/05-operations.md) | Operations: systemd unit, logs, daily report, alerts, incident playbooks, day-14 application |
| [docs/06](docs/06-risk-and-detection.md) | Risk and detection: threat model, humanizer specifics, residual risk, physical upgrade path |

## Dev commands

```bash
pytest -q                            # full suite
syringe simulate --days 15 --seed 42 # 15-day dry run on the fake layer
syringe schedule                     # today's stagger map
syringe session tester-01 --dry      # flow walk without a device
```
