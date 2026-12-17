"""Markdown report: per-tester health + the 12/12 readiness gate."""

from __future__ import annotations

from datetime import date

from .config import Config
from .tracker import Tracker


def render_report(cfg: Config, tracker: Tracker, today: date,
                  required_testers: int = 12, required_days: int = 14) -> str:
    rd = tracker.readiness(today, required_testers, required_days)
    lines: list[str] = []
    lines.append(f"# Syringe farm report — {today.isoformat()}")
    lines.append("")
    lines.append("| Tester | Profile | Device | Opt-in | Streak | Sessions 7d | Last seen | Health |")
    lines.append("|---|---|---|---|---|---|---|---|")
    seen = tracker.last_seen_map()
    for acct in cfg.account_list:
        dev = cfg.device_for(acct.id)
        opt_in = tracker.opt_in_date(acct.id)
        st = rd.streaks.get(acct.id, 0)
        s7 = tracker.sessions_last_days(acct.id, today)
        ls = seen.get(acct.id)
        ls_s = ls.date().isoformat() if ls else "—"
        health = "READY" if acct.id in rd.ready else (
            dict(rd.not_ready).get(acct.id, "no opt-in"))
        lines.append(
            f"| {acct.id} | {acct.profile} | {dev.model} (api {dev.android}) "
            f"| {opt_in.isoformat() if opt_in else '—'} | {st} | {s7} | {ls_s} | {health} |"
        )
    lines.append("")
    if rd.gate_passed is not None:
        lines.append(f"**GATE: READY** — {rd.ready_count}/{required_testers} testers "
                     f"with ≥{required_days} consecutive active days. Apply for production access.")
    else:
        lines.append(f"**GATE: {rd.ready_count}/{required_testers} ready** "
                     f"(need {required_days} consecutive days)")
        if rd.not_ready:
            lines.append("")
            lines.append("Blocked testers:")
            for aid, reason in rd.not_ready:
                lines.append(f"- {aid}: {reason}")
    lines.append("")
    return "\n".join(lines)