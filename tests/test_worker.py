from __future__ import annotations

from datetime import date

from syringe.emulator import EmulatorCtl
from syringe.fakes import FakeAdb, FakeClock, FakeSpawner
from syringe.scheduler import Wake
from syringe.tracker import Tracker
from syringe.worker import RotationWorker


class ClassifyingRunner:
    """Emulator runner that fakes -list-avds."""

    def __call__(self, argv):
        if "-list-avds" in argv:
            return "tester-01\ntester-02\n"
        return ""


def make_worker(cfg, tmp_path, clock=None):
    clock = clock or FakeClock()
    adb = FakeAdb()
    spawner = FakeSpawner()
    ctl = EmulatorCtl(avd=cfg.avd, runner=ClassifyingRunner(), spawn=spawner,
                      adb_factory=lambda serial: adb)
    tracker = Tracker(tmp_path / "w.db")
    return RotationWorker(cfg=cfg, tracker=tracker, ctl=ctl, flows=None,
                          adb_factory=lambda serial: adb,
                          clock=clock.now, sleep=clock.sleep), tracker, spawner, adb


def test_slot_boots_session_kills(cfg, tmp_path, flows):
    worker, tracker, spawner, adb = make_worker(cfg, tmp_path)
    worker.flows = flows
    wake = Wake(account_id="tester-01", day=date(2026, 1, 10), minute=480,
                session_budget_s=240, session_count=1)
    out = worker.run_slot(wake)
    assert out.booted
    assert out.killed
    assert out.result is not None and out.result.ok()
    assert out.result.actions > 0
    # spawn happened with the device's port + serialno prop
    argv = spawner.spawned[0]
    assert "-ports" in argv
    assert any(a.startswith("ro.serialno=") for a in argv)
    # session recorded
    assert tracker.sessions_today("tester-01", date(2026, 1, 10)) == 1


def test_slot_boot_timeout_still_kills(cfg, tmp_path, flows):
    class DeadAdb(FakeAdb):
        def boot_completed(self, timeout_s=240):
            return False

    adb = DeadAdb()
    spawner = FakeSpawner()
    clock = FakeClock()
    ctl = EmulatorCtl(avd=cfg.avd, runner=ClassifyingRunner(), spawn=spawner,
                      adb_factory=lambda serial: adb)
    worker = RotationWorker(cfg=cfg, tracker=Tracker(tmp_path / "w2.db"), ctl=ctl,
                            flows=flows, adb_factory=lambda serial: adb,
                            clock=clock.now, sleep=clock.sleep)
    wake = Wake(account_id="tester-02", day=date(2026, 1, 10), minute=480,
                session_budget_s=240, session_count=1)
    out = worker.run_slot(wake)
    assert not out.booted
    assert out.killed
    assert "timeout" in out.error


def test_run_day_serial_order(cfg, tmp_path, flows):
    worker, tracker, spawner, adb = make_worker(cfg, tmp_path)
    worker.flows = flows
    day = date(2026, 1, 10)
    outcomes = worker.run_day(day)
    assert outcomes  # at least one slot ran
    # every outcome booted + killed
    for o in outcomes:
        assert o.booted and o.killed
    # serial: one emulator spawn at a time, all with unique ports
    ports = []
    for argv in spawner.spawned:
        ports.append(argv[argv.index("-ports") + 1])
    assert len(ports) == len(set(ports)) or len(ports) == 1


def test_hard_cap_breaks_multi_session(cfg, tmp_path, flows):
    worker, tracker, spawner, adb = make_worker(cfg, tmp_path)
    worker.flows = flows
    # hard cap tiny -> second session skipped
    cfg2 = _with_slot(cfg, hard_cap_s=1)
    worker.cfg = cfg2
    wake = Wake(account_id="tester-01", day=date(2026, 1, 10), minute=480,
                session_budget_s=300, session_count=3)
    out = worker.run_slot(wake)
    assert out.booted and out.killed
    assert tracker.sessions_today("tester-01", date(2026, 1, 10)) <= 1


def _with_slot(cfg, **kw):
    from dataclasses import replace

    from syringe.config import Config
    slot = replace(cfg.slot, **kw)
    return replace(cfg, slot=slot)