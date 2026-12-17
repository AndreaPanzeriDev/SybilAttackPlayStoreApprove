"""15-day dry run: fake device layer, frozen-ish clock, real scheduler+tracker.

Seeds opt-ins on a provisioning day, then runs `days` of rotation through the
real RotationWorker with FakeAdb/FakeEmulator, writing sessions jsonl + a
markdown report into the output dir.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import Config
from .emulator import EmulatorCtl
from .fakes import FakeAdb, FakeClock, FakeSpawner
from .flows import FlowGraph
from .report import render_report
from .scheduler import plan_day
from .session import SessionEngine
from .tracker import Tracker
from .worker import RotationWorker


class SimDay:
    """Advance a virtual date across a simulated day."""

    def __init__(self, start: date):
        self.current = start

    def next(self) -> date:
        d = self.current
        self.current += timedelta(days=1)
        return d


def simulate(cfg: Config, flows: FlowGraph, days: int = 15, seed: int = 42,
             out_dir: str | Path = "state/sim", opt_in_day_offset: int = -1,
             required_testers: int = 12) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    clock = FakeClock(t0=0.0)
    db = Tracker(out / f"syringe-sim-{seed}.db")
    spawner = FakeSpawner()
    ctl = EmulatorCtl(avd=cfg.avd, runner=lambda argv: "", spawn=spawner,
                      adb_factory=lambda serial: FakeAdb(serial))

    # Provisioning day: everyone opts in (recorded one day before the window).
    first_day = date.today()
    opt_in = first_day + timedelta(days=opt_in_day_offset)
    for acct in cfg.account_list:
        db.record_opt_in(acct.id, opt_in)

    worker = RotationWorker(cfg=cfg, tracker=db, ctl=ctl, flows=flows,
                            adb_factory=lambda serial: FakeAdb(serial),
                            clock=clock.now, sleep=clock.sleep)

    sessions_path = out / f"sessions-{seed}.jsonl"
    all_rows: list[dict] = []
    sim = SimDay(first_day)

    for _ in range(days):
        day = sim.next()
        wakes = plan_day(cfg, day)
        # per-wake session: run engine directly on fake adb (no real boot waits)
        for wake in wakes:
            acct = cfg.accounts[wake.account_id]
            dev = cfg.device_for(wake.account_id)
            adb = FakeAdb(f"emulator-{dev.console_port}")
            seed_val = rng.randint(1, 99999)
            engine = SessionEngine(adb=adb, flows=flows, package=cfg.package,
                                   clock=clock.now, sleep=clock.sleep,
                                   state_dir=str(out))
            result = engine.run(acct, budget_s=wake.session_budget_s, rng_seed=seed_val)
            started = datetime.combine(day, datetime.min.time()) + \
                timedelta(minutes=wake.minute, seconds=seed_val % 60)
            db.record_session(account_id=wake.account_id, day=day,
                              duration_s=result.duration_s, actions=result.actions,
                              seed=seed_val, error=result.error, started_at=started)
            all_rows.append({
                "account": wake.account_id, "day": day.isoformat(),
                "wake": wake.hhmm, "duration_s": result.duration_s,
                "actions": result.actions, "steps": len(result.steps),
                "error": result.error,
            })

    with open(sessions_path, "w") as fh:
        for row in all_rows:
            fh.write(json.dumps(row) + "\n")

    today = sim.current - timedelta(days=1)
    report_md = render_report(cfg, db, today, required_testers=required_testers)
    report_path = out / f"report-{seed}.md"
    report_path.write_text(report_md)

    rd = db.readiness(today, required_testers)
    return {
        "days": days, "seed": seed, "sessions": len(all_rows),
        "ready": rd.ready_count, "required": required_testers,
        "gate": rd.gate_passed is not None,
        "sessions_jsonl": str(sessions_path), "report": str(report_path),
        "report_md": report_md,
    }