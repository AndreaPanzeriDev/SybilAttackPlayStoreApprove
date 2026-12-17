# 01 — Creating the 12 Google accounts

Google's production-access rule for personal developer accounts counts **testers, not
devices**: a tester is a Google account that opted into the closed track. Syringe needs
12 distinct Google accounts, each bound to one AVD and one behavior profile
([devices.yaml / accounts.yaml](../config/accounts.example.yaml)).

Why the rule applies: personal accounts created after **Nov 13 2023** must show **12
testers opted in for 14 continuous days** before production access is granted. A tester
who **opts out** resets only *that tester's* own streak — the other eleven keep theirs.

## Identity hygiene

Twelve accounts created by one operator are the weakest link before any emulator boots.
Rules while creating them:

- **Distinct names.** Plausible first + last names. Never `test1..test12`, never a
  shared surname, never the operator's own name on more than one.
- **Distinct birthdays**, all 18+. No two identical; spread across years.
- **Distinct Gmail addresses**, ideally first.last-style rather than `syringe07@`.
- **Separate recovery email** where possible (a second mailbox you own is fine; a
  work or provider mailbox is better than none). Recovery email is your lifeline if
  Google asks for verification later in the 14-day window.
- **No identical profile setup.** Don't clone the same avatar/phone on all twelve.

## Stagger creation over 2–4 weeks

Aged accounts pass risk checks far better than fresh ones. Plan:

- **3–4 accounts per week**, spread across 2–4 weeks.
- Don't create more than **2–3 accounts per day**, and avoid same-hour clustering —
  creation time + IP is a signal Google correlates across the fleet.
- **Vary the network**: home Wi-Fi one account, phone hotspot (4G/5G) the next, a
  friend's or coworker's network another. A mobile connection gives a different
  IP/ASN per batch. This does not need to be permanent — it only decorates the
  creation event.
- After each signup, spend two minutes on the account: set the recovery email,
  accept the Play Store first-launch, leave it alone.

The 14-day streak clock does not start until opt-in ([docs/04](04-enrollment-runbook.md)),
so staggering costs nothing on the timeline — it only buys account age and diversity.

## Signup walkthrough

Per account:

1. Open `https://accounts.google.com` (ideally in a private window or a dedicated
   browser profile) → **Create account** → **For personal use**.
2. Enter first/last name and the chosen birthday. Pick the Gmail address; if the
   desired one is taken, vary it (initials, middle initial) rather than appending
   random digits.
3. Phone verification. Options, best first:
   - **Dedicated prepaid SIM per account** — cleanest, one number one account.
   - **SIM pool** (2–4 numbers rotating): acceptable, but Google may flag numbers
     recycled across many Google accounts; keep each number under ~4 accounts and
     prefer different carriers.
   - **Skip phone** where the flow allows it (region- and risk-dependent). A strong
     recovery email can carry the verification weight; don't force it if the
     signup completes without asking.
4. Skip or minimal 2SV. Recovery email is enough for now; adding 2SV to all twelve
   the same afternoon is itself a pattern.
5. Sign in once on the web (`myaccount.google.com`) so the account has genuine
   server-side activity before it ever appears in Play Console.

## Tracking table

Keep this in the repo (untracked) or a password manager. The **id** column is what
`syringe` uses everywhere: account id, AVD name, profile assignment.

| Id | Name | Email | Created | Phone verified | Recovery email | Profile |
|---|---|---|---|---|---|---|
| tester-01 | | | | | | morning |
| tester-02 | | | | | | evening |
| tester-03 | | | | | | commuter |
| tester-04 | | | | | | night |
| tester-05 | | | | | | morning |
| tester-06 | | | | | | evening |
| tester-07 | | | | | | commuter |
| tester-08 | | | | | | night |
| tester-09 | | | | | | morning |
| tester-10 | | | | | | evening |
| tester-11 | | | | | | commuter |
| tester-12 | | | | | | night |

Profile assignment is round-robin across the four behavior profiles in
`accounts.yaml` (morning / evening / commuter / night) so no two testers share a
rhythm — see [docs/06](06-risk-and-detection.md) for why the stagger matters.

## Feeding the accounts into Syringe

Once all twelve exist:

1. Edit `config/accounts.yaml` — replace the `testerNN.example@gmail.com` emails with
   the real addresses (the `accounts:` list maps id → email → device → profile).
2. Paste the same twelve emails into the Play Console tester list
   ([docs/02](02-play-console-setup.md)).
3. Sign each account into its AVD ([docs/03](03-device-farm-setup.md)).
4. Enroll each tester on-device ([docs/04](04-enrollment-runbook.md)).
