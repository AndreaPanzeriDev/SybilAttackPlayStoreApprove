# 02 — Play Console setup

Everything on the console side: app creation, the closed-testing track, the 12 tester
emails, and the opt-in link that only exists **after the track is published**.

Prerequisites: a personal Play Console developer account (the one-time $25
registration; created after Nov 13 2023 → subject to the 12-tester rule) and a signed
release **AAB** for the app under test.

## Create the app

1. `https://play.google.com/console` → **Create app**.
2. Fill in: app name, default language, app or game, free or paid, the required
   declarations (ads, content, app access).
3. Complete the store listing (title, short/full description, icon, feature graphic,
   screenshots). Play requires a full listing before any track can be reviewed —
   do not defer this to the end.

Record the **package name** (application id). It goes into
`config/syringe.yaml` as `package:` and drives every command's `--package` default.

## Upload the AAB and create the closed track

1. **Testing → Closed testing → Create new track** (name it whatever you like, e.g.
   `window-1`).
2. **Manage tracks → window-1 → Create release** and upload the AAB (or, if the app
   was already on production, promote the latest production release onto the
   closed track instead).
3. Release notes: anything plausible.

## Add the 12 tester emails

1. **Testing → Closed testing → Testers** (on the track) → **Create tester list**
   or open the track's tester section directly.
2. Paste all twelve emails from the
   [docs/01 tracking table](01-creating-the-12-google-accounts.md).
3. Optionally create a **Google Group** and add its address as the single tester —
   easier to manage (one add/remove instead of twelve), at the cost of one extra
   shared identifier. Twelve individual emails is the lower-entropy-looking choice;
   the group is the operationally simpler one. Either satisfies the rule as long as
   twelve *individual accounts* end up opted in.

## Reviewers and rollout

- **Testing → Setup → Reviewers / app access** if the form asks (test tracks on new
  accounts generally only need the standard declarations).
- **Save**, clear any store-listing warnings, then **Review release** and
  **Rollout to closed testing**.

The release must actually be **published** — a saved-but-unrolled release shows no
opt-in link.

## The opt-in link appears only after publish

Once the closed track is live, the **Testing overview** page shows the tester
opt-in link:

```text
https://play.google.com/apps/testing/<package>
```

This is the same URL Syringe builds from `opt_in_url_template` in
`config/syringe.yaml`. Before publish it 404s or shows "not found" — that is
expected, not a bug in the farm.

Verification: open the URL on any signed-in device or browser. You should see the
app's testing page with a **Become a tester** button. `syringe enroll`
([docs/04](04-enrollment-runbook.md)) opens exactly this URL on each AVD and taps
that button.

## Verifying tester count

- The tester list under the track shows each email; after a tester opts in, their
  status flips to opted-in and the Testing overview surfaces the opted-in count.
- Target: **12 of 12** opted in. The farm's own view is
  `syringe report` (opt-in dates + streaks from the tracker); the console is the
  source of truth for what Google sees.

## App updates during the 14-day window

Allowed and normal:

- Build a new AAB and **roll it out to the closed track** (Testing → window-1 →
  Create release). Do **not** promote to production — production access is the thing
  you're earning.
- Testers' installed clients update via Play the way any tester's would; no
  re-enrollment is needed (opt-in is per account, not per build).
- A fresh install/update that crashes mid-session shows up as an error row in the
  tracker — playbook in [docs/05](05-operations.md).

## What to expect during the 14 days

- Testing overview: opted-in tester count climbing as enrollments land.
- A tester who **opts out** (or signs out) resets *their own* streak; the tracker's
  streak floors at the opt-in date and gaps break it (`tracker.streak`). Re-enroll
  promptly ([docs/05](05-operations.md)).
- Reports/reviews on the track may appear; nothing else is required until the gate
  `GATE: READY 12/12` flips in `syringe report`.
- Day 15+: **Testing → Production access → request production access**
  ([docs/05](05-operations.md)).
