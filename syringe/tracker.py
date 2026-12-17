"""Sqlite tracker: opt-ins, sessions, streaks, readiness gate."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS opt_ins (
    account_id TEXT PRIMARY KEY,
    opted_in   TEXT NOT NULL          -- ISO date
);
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  TEXT NOT NULL,
    day         TEXT NOT NULL,        -- ISO date the session happened
    started_at  TEXT NOT NULL,
    duration_s  REAL NOT NULL,
    actions     INTEGER NOT NULL,
    seed        INTEGER NOT NULL,
    error       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_account_day ON sessions(account_id, day);
"""


@dataclass
class Readiness:
    today: date
    required_testers: int
    required_days: int
    ready: list[str]
    not_ready: list[tuple[str, str]]  # (account_id, reason)
    streaks: dict[str, int]

    @property
    def ready_count(self) -> int:
        return len(self.ready)

    @property
    def gate_passed(self) -> int | None:
        return self.ready_count if self.ready_count >= self.required_testers else None


def streak_upto(active_days: set[date], opt_in: date, today: date) -> int:
    """Consecutive active days ending yesterday-or-today, floored at opt_in."""
    streak = 0
    cursor = today
    while cursor >= opt_in:
        if cursor in active_days:
            streak += 1
        elif cursor < today:
            # a gap before *today* resets the streak; today may still be pending
            if streak > 0:
                break
        cursor -= timedelta(days=1)
    return streak


class Tracker:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # -- opt-ins ---------------------------------------------------------
    def record_opt_in(self, account_id: str, day: date) -> None:
        self.conn.execute(
            "INSERT INTO opt_ins(account_id, opted_in) VALUES(?, ?) "
            "ON CONFLICT(account_id) DO UPDATE SET opted_in=excluded.opted_in",
            (account_id, day.isoformat()),
        )
        self.conn.commit()

    def opt_in_date(self, account_id: str) -> date | None:
        row = self.conn.execute(
            "SELECT opted_in FROM opt_ins WHERE account_id=?", (account_id,)
        ).fetchone()
        return date.fromisoformat(row[0]) if row else None

    # -- sessions ----------------------------------------------------------
    def record_session(self, account_id: str, day: date, duration_s: float,
                       actions: int, seed: int, error: str = "",
                       started_at: datetime | None = None) -> None:
        self.conn.execute(
            "INSERT INTO sessions(account_id, day, started_at, duration_s, actions, seed, error) "
            "VALUES(?,?,?,?,?,?,?)",
            (account_id, day.isoformat(),
             (started_at or datetime.combine(day, datetime.min.time())).isoformat(),
             duration_s, actions, seed, error),
        )
        self.conn.commit()

    def sessions_today(self, account_id: str, day: date) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE account_id=? AND day=?",
            (account_id, day.isoformat()),
        ).fetchone()
        return int(row[0])

    def active_days(self, account_id: str) -> set[date]:
        rows = self.conn.execute(
            "SELECT DISTINCT day FROM sessions WHERE account_id=? AND error=''",
            (account_id,),
        ).fetchall()
        return {date.fromisoformat(r[0]) for r in rows}

    def sessions_last_days(self, account_id: str, today: date, days: int = 7) -> int:
        lo = (today - timedelta(days=days - 1)).isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE account_id=? AND day>=? AND error=''",
            (account_id, lo),
        ).fetchone()
        return int(row[0])

    def last_seen_map(self) -> dict[str, datetime]:
        rows = self.conn.execute(
            "SELECT account_id, MAX(started_at) FROM sessions WHERE error='' GROUP BY account_id"
        ).fetchall()
        return {aid: datetime.fromisoformat(ts) for aid, ts in rows}

    # -- readiness -----------------------------------------------------------
    def streak(self, account_id: str, today: date) -> int:
        opt_in = self.opt_in_date(account_id)
        if opt_in is None:
            return 0
        return streak_upto(self.active_days(account_id), opt_in, today)

    def readiness(self, today: date, required_testers: int = 12,
                  required_days: int = 14) -> Readiness:
        ready: list[str] = []
        not_ready: list[tuple[str, str]] = []
        streaks: dict[str, int] = {}
        for aid in sorted({a for (a,) in self.conn.execute("SELECT DISTINCT account_id FROM opt_ins")}):
            opt_in = self.opt_in_date(aid)
            st = self.streak(aid, today)
            streaks[aid] = st
            if opt_in is None:
                not_ready.append((aid, "no opt-in"))
            elif opt_in > today - timedelta(days=required_days - 1):
                not_ready.append((aid, f"opt-in too recent ({opt_in.isoformat()})"))
            elif st < required_days:
                not_ready.append((aid, f"streak {st}/{required_days}"))
            else:
                ready.append(aid)
        return Readiness(today=today, required_testers=required_testers,
                         required_days=required_days, ready=ready,
                         not_ready=not_ready, streaks=streaks)