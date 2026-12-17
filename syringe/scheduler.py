"""Staggered scheduler: when does each tester spawn on a given day?

Seeded per (account.id, day) so the same day always produces the same wake
map. Rescue policy: an account silent > 20h jumps the queue (its streak is
about to break).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .config import Config, fmt_hhmm


class SchedulerError(ValueError):
    pass


MIN_GAP_MIN = 25  # minutes between consecutive spawns (stagger floor)
RESCUE_H = 20.0   # hours of silence before rescue kicks in


@dataclass(frozen=True)
class Wake:
    account_id: str
    day: date
    minute: int          # minutes from midnight
    session_budget_s: int
    session_count: int   # planned sessions this day
    rescue: bool = False

    @property
    def hhmm(self) -> str:
        return fmt_hhmm(self.minute)


def plan_day(cfg: Config, day: date, accounts: list[str] | None = None) -> list[Wake]:
    """Wake moments for every account on `day`, sorted by time."""
    ids = accounts or list(cfg.accounts)
    wakes: list[Wake] = []
    for aid in ids:
        acct = cfg.accounts[aid]
        prof = cfg.profiles[acct.profile]
        rng = random.Random(f"{acct.id}:{day.isoformat()}")
        count = rng.randint(prof.sessions_min, prof.sessions_max)
        lo, hi = prof.start, prof.end
        minute = rng.randint(lo, hi)
        for k in range(count):
            if k:
                minute += MIN_GAP_MIN + rng.randint(5, 80)
                if minute > hi:
                    break  # window full; extra sessions drop
            budget = rng.randint(prof.session_min, prof.session_max) * 60
            wakes.append(Wake(account_id=aid, day=day, minute=minute,
                              session_budget_s=budget, session_count=count))
    wakes.sort(key=lambda w: (w.day, w.minute, w.account_id))
    return wakes


def pick_next(cfg: Config, wakes: list[Wake], now: datetime,
              done: dict[str, int], last_seen: dict[str, datetime] | None = None) -> Wake | None:
    """Choose the next slot.

    Rescue first: an account silent > RESCUE_H hours jumps the queue (its
    streak is about to break), even if its window hasn't come due yet.
    Otherwise the earliest due wake wins.
    """
    last_seen = last_seen or {}
    now_min = now.hour * 60 + now.minute
    candidates = [w for w in wakes
                  if w.day == now.date() and done.get(w.account_id, 0) < w.session_count]
    due = [w for w in candidates if w.minute <= now_min]

    silent = sorted(
        aid for aid, seen in last_seen.items()
        if (now - seen).total_seconds() / 3600.0 > RESCUE_H
    )
    in_flight = {w.account_id for w in due}
    for aid in silent:
        if aid not in in_flight:
            prof = cfg.profiles[cfg.accounts[aid].profile]
            budget = (prof.session_min + prof.session_max) // 2 * 60
            return Wake(account_id=aid, day=now.date(), minute=now_min,
                        session_budget_s=budget, session_count=1, rescue=True)
    if not due:
        return None
    return due[0]


def preview_lines(cfg: Config, day: date) -> list[str]:
    """Human-readable stagger map: one row per wake."""
    wakes = plan_day(cfg, day)
    lines = [f"# stagger map for {day.isoformat()}  ({len(wakes)} wakes)"]
    for w in wakes:
        acct = cfg.accounts[w.account_id]
        prof = cfg.profiles[acct.profile]
        tag = " [RESCUE]" if w.rescue else ""
        lines.append(
            f"{w.hhmm}  {w.account_id:<12} profile={prof.key:<10} "
            f"budget={w.session_budget_s // 60}m x{w.session_count}{tag}"
        )
    return lines