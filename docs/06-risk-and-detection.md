# 06 — Risk and detection

What Google could see, what Syringe does about it, and what honestly remains. Read
this alongside the humanizer (`syringe/humanize.py`), the scheduler
(`syringe/scheduler.py`) and the tracker (`syringe/tracker.py`).

## Threat model

| Signal | Mitigation | Residual risk |
|---|---|---|
| **IP clustering** — 12 accounts, one farm, one residential IP | Creation spread over 2–4 weeks across diverse networks ([docs/01](01-creating-the-12-google-accounts.md)); enrollment spread over a day ([docs/04](04-enrollment-runbook.md)) so opt-ins don't share a timestamp burst | All *session* traffic still originates from one host IP; a reviewer cross-referencing tester sign-in geography sees one location |
| **Fixed emulator serialno** — `ro.serialno` defaults to one token per emulator build (`EMULATOR37X3X10X0`), twelve AVDs = one fingerprint | Per-AVD override `-prop ro.serialno=SYR<crc32(device-id)>` on every boot (`emulator.py::serial_tag_for`); explicit `serialno:` allowed in devices.yaml | The `SYR` prefix is itself a pattern if Google ever learns it; the override fixes serial, not the rest of the build props |
| **Hardware fingerprints** — identical AVD hardware across testers | Varied device profiles (Pixel 4a…9), API 33/34/35 image mix, per-profile locale + timezone (`accounts.yaml`) | All guests are x86_64; `ro.build.*`, qemu/goldfish markers still read as emulator |
| **Zero engagement** — an app opened and left idle is the classic bot shape | Humanized engine: ±8 px tap jitter, log-normal dwells (0.4–3.5 s), longer read dwells (1.5–9 s), ~5% mistap-and-correct, distance-eased swipe durations (180–650 ms), ambient detours (15% background idle, 10% Play Store browse, 10% launcher wander), weighted random walks over `flows/app-flows.yaml` | Input is still `adb shell input tap/swipe` — no capacitive pressure/area, no sensor noise; the walk is a Markov graph, not a mind |
| **Synchronized spawns** — every tester active at the same hour | Seeded per `(account, day)` wake map (same day always replays the same), ≥25-min minimum gap between spawns (+5–80 min jitter), 4 behavior profiles across morning/evening/commuter/night windows, 1–3 sessions/day, >20 h silence triggers a rescue wake | One host clock; all four profile timezones are European; session counts per profile are correlated by construction |
| **Account creation clustering** — 12 accounts created same week, same IP | Staggered 2–4 weeks, ≤2–3/day, varied networks ([docs/01](01-creating-the-12-google-accounts.md)) | Google's creation-time records (IP, device, hour) already exist server-side and can't be edited |
| **Production-access human review** — a person reads the telemetry | Genuine-looking per-session activity: tracker rows with duration, action counts, per-session seeds and error states; real in-app navigation with ambient detours, not fixed macros | The reviewer can also inspect the *tester accounts'* whole history: twelve near-simultaneous creations, one IP, emulator guest props |

## The humanizer, concretely

- Tap coordinates: fractional screen targets ±8 px uniform jitter, clamped to screen.
- Inter-action pause: log-normal, clipped to 0.4–3.5 s; post-arrival "reading"
  pause 1.5–9 s.
- ~5% of taps land near-but-off target (spread `max(w,h)/12`), then get corrected —
  the miss is logged as its own step.
- Swipe duration scales with distance (180–650 ms band) with ±12–18% scatter.
- Between actions, ambient rolls: home + 20–90 s idle + relaunch (15%), Play Store
  detour with 4–12 s dwell (10%), launcher wander (10%).

Session RNG is seeded per `(account, rng_seed)` — reproducible sessions, which is
what makes `syringe session --dry` and `syringe simulate` faithful rehearsals.

## Honest residual risk

1. **Single host IP.** Every tester's Play traffic exits one residential IP. This
   is the strongest correlation in the whole design and it is *not* mitigated — only
   softened by spread-out creation. A physical upgrade distributed across networks
   fixes it; nothing on one host does.
2. **Emulator guest props.** `ro.build.fingerprint`, `ro.hardware`, qemu/goldfish
   markers and missing real sensors are visible to any app with permission and to
   Play's own collection. The serialno override and profile/API mix diversify, but
   the guest is still a guest.
3. **Genuine-activity checks.** Google controls server-side truth: it knows when
   each account was created, what it did on web, whether installs came from Play,
   and whether engagement looks real. Syringe fakes the *in-app* half well; the
   account half depends on [docs/01](01-creating-the-12-google-accounts.md) hygiene
   and on the accounts having any real web history.
4. **Community evidence.** Closed-tester exchanges report emulators are strictly
   filtered — this is why the design carries fingerprint diversity, humanized
   sessions and staggered wakes rather than one script run twelve times.

## Physical upgrade path

The architecture already anticipates real phones. `devices.yaml` has `kind:
physical` and a `serialno` field; `RotationWorker`, the scheduler and the tracker
key on account ids and never on the emulator specifically.

```yaml
devices:
  - {id: phone-01, kind: physical, avd_name: "", console_port: 5554,
     model: Galaxy S22, android: 34, serialno: <adb serial>}
```

- `devices/wifi-adb.sh <port> on|off` switches a device between USB and TCP-mode
  adb for remote poking.
- The one code touchpoint: the worker builds serials as `emulator-<console_port>`;
  physical devices need the serial from devices.yaml wired into that lookup.
- `RotationWorker.run_day(max_parallel=...)` is the documented knob for booting
  several devices at once — irrelevant on this host (RAM-bound), useful once real
  phones are the fleet.
- Tracker, streaks, report, gate and the production-access application are unchanged.

Moving testers to physical hardware removes residual risks 1–3 in order of impact:
real IPs (per-device networks), real build props, real sensors.
