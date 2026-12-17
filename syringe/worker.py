"""Serial rotation worker: boot one tester, run its session, kill, move on."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

from .adb import Adb
from .config import Config
from .emulator import EmulatorCtl, wait_boot
from .flows import FlowGraph
from .scheduler import Wake, plan_day
from .session import SessionEngine, SessionResult
from .tracker import Tracker

Sleeper = Callable[[float], None]
Clock = Callable[[], float]


@dataclass
class SlotOutcome:
    wake: Wake
    booted: bool = False
    boot_s: float = 0.0
    result: SessionResult | None = None
    killed: bool = False
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.booted and (self.result is None or self.result.ok())


class RotationWorker:
    def __init__(
        self,
        cfg: Config,
        tracker: Tracker,
        ctl: EmulatorCtl,
        flows: FlowGraph,
        adb_factory: Callable[[str], Adb] = Adb,
        clock: Clock = time.monotonic,
        sleep: Sleeper = time.sleep,
        package: str | None = None,
    ):
        self.cfg = cfg
        self.tracker = tracker
        self.ctl = ctl
        self.flows = flows
        self.adb_factory = adb_factory
        self.clock = clock
        self.sleep = sleep
        self.package = package or cfg.package

    def run_slot(self, wake: Wake) -> SlotOutcome:
        """One full slot: boot -> wait -> session(s) -> record -> kill."""
        acct = self.cfg.accounts[wake.account_id]
        dev = self.cfg.device_for(wake.account_id)
        out = SlotOutcome(wake=wake)
        t0 = self.clock()

        # -- clear any stale device on this port (crashed previous slot) ---
        serial = f"emulator-{dev.console_port}"
        adb = self.adb_factory(serial)
        try:
            if any(s == serial for s, _ in adb.devices()):
                adb.kill()
                self.sleep(5)
        except Exception:
            pass

        # -- boot ----------------------------------------------------------
        proc = self.ctl.boot(dev)
        try:
            ok = wait_boot(adb, timeout_s=self.cfg.slot.boot_timeout_s)
        except Exception as exc:  # boot wait exploded
            ok = False
            out.error = f"boot: {exc}"
        out.booted = ok
        out.boot_s = round(self.clock() - t0, 1)
        if not ok:
            out.error = out.error or "boot: sys.boot_completed timeout"
            self._kill(dev, adb, out)
            return out

        # -- session (budget = min(profile max, hard cap - elapsed - teardown))
        budget = wake.session_budget_s
        for _ in range(wake.session_count):
            elapsed = self.clock() - t0
            room = self.cfg.slot.hard_cap_s - elapsed - self.cfg.slot.teardown_s
            if room < 60:
                break
            engine = SessionEngine(
                adb=adb, flows=self.flows, package=self.package,
                user=None, clock=self.clock, sleep=self.sleep,
                state_dir=self.cfg.state_dir,
            )
            result = engine.run(acct, budget_s=min(budget, room),
                                rng_seed=int(self.clock() * 1000) % 100000)
            out.result = result
            if result.ok():
                self.tracker.record_session(
                    account_id=wake.account_id, day=wake.day,
                    duration_s=result.duration_s, actions=result.actions,
                    seed=result.seed, error="",
                )
            else:
                self.tracker.record_session(
                    account_id=wake.account_id, day=wake.day,
                    duration_s=result.duration_s, actions=result.actions,
                    seed=result.seed, error=result.error,
                )
            if self.clock() - t0 >= self.cfg.slot.hard_cap_s:
                break

        self._kill(dev, adb, out)
        return out

    def _kill(self, dev, adb: Adb, out: SlotOutcome) -> None:
        try:
            adb.kill()
        finally:
            out.killed = True

    def run_day(self, day: date | None = None, max_parallel: int = 1) -> list[SlotOutcome]:
        """Drain the day's wake queue serially (earliest minute first).

        The daemon (``syringe run --loop``) calls this per day; the simulator
        calls it with a frozen clock. ``max_parallel`` is the documented knob
        for booting several AVDs at once later on.
        """
        from .scheduler import pick_next

        day = day or date.today()
        wakes = plan_day(self.cfg, day)
        outcomes: list[SlotOutcome] = []
        # Process wakes in due order; pick_next adds rescue logic on top.
        pending = sorted(wakes, key=lambda w: (w.minute, w.account_id))
        last_seen = self.tracker.last_seen_map()
        while pending:
            done_counts = {aid: self.tracker.sessions_today(aid, day) for aid in self.cfg.accounts}
            # synthesise a 'now' at the head wake's minute so pick_next can rank
            head = pending[0]
            now = datetime.combine(head.day, datetime.min.time()) + \
                  __import__("datetime").timedelta(minutes=head.minute)
            wake = pick_next(self.cfg, pending, now, done_counts, last_seen=last_seen)
            if wake is None:
                break
            pending.remove(wake)
            outcomes.append(self.run_slot(wake))
            last_seen[wake.account_id] = now
        return outcomes