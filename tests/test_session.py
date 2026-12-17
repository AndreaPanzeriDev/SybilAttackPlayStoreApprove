from __future__ import annotations

import random

from syringe.fakes import FakeAdb, FakeClock
from syringe.flows import FlowGraph
from syringe.session import SessionEngine


def make_engine(clock, adb, flows, tmp_path=None):
    return SessionEngine(adb=adb, flows=flows, package="com.example.app",
                         clock=clock.now, sleep=clock.sleep,
                         state_dir=tmp_path or "state")


ACCOUNT = None


def get_account(cfg):
    return cfg.accounts["tester-01"]


def test_session_deterministic(cfg, flows, tmp_path):
    acct = get_account(cfg)
    seqs = []
    for _ in range(2):
        clock = FakeClock()
        adb = FakeAdb()
        eng = make_engine(clock, adb, flows, tmp_path)
        res = eng.run(acct, budget_s=300, rng_seed=777)
        seqs.append([(s.screen, s.kind) for s in res.steps])
    assert seqs[0] == seqs[1]
    assert res.ok()
    assert res.actions > 5


def test_session_respects_budget(cfg, flows, tmp_path):
    acct = get_account(cfg)
    clock = FakeClock()
    adb = FakeAdb()
    eng = make_engine(clock, adb, flows, tmp_path)
    res = eng.run(acct, budget_s=120, rng_seed=5)
    # Budget is checked before each action; overshoot is bounded by one
    # final action's sleeps (worst case: an ambient idle window, ~90s).
    assert res.duration_s <= 120 + 120
    assert res.ok()


def test_session_wakes_and_launches(cfg, flows, tmp_path):
    acct = get_account(cfg)
    clock = FakeClock()
    adb = FakeAdb()
    eng = make_engine(clock, adb, flows, tmp_path)
    res = eng.run(acct, budget_s=200, rng_seed=3)
    kinds = [s.kind for s in res.steps]
    assert kinds[0] == "wake"
    assert "launch" in kinds
    assert adb.focus() == "com.example.app/.MainActivity"


def test_session_gestures_reach_device(cfg, flows, tmp_path):
    acct = get_account(cfg)
    clock = FakeClock()
    adb = FakeAdb()
    eng = make_engine(clock, adb, flows, tmp_path)
    eng.run(acct, budget_s=400, rng_seed=9)
    joined = " ".join(adb.shell_strs())
    assert "input tap" in joined
    assert "input swipe" in joined


def test_session_ambient_background_happens(cfg, flows, tmp_path):
    acct = get_account(cfg)
    clock = FakeClock()
    adb = FakeAdb()
    eng = make_engine(clock, adb, flows, tmp_path)
    res = eng.run(acct, budget_s=900, rng_seed=1)
    kinds = {s.kind for s in res.steps}
    # with 0.15+0.10+0.10 ambient over a long walk, at least one side-trip shows
    assert kinds & {"background", "playstore", "home"}


def test_dry_run_no_device(cfg, flows):
    acct = get_account(cfg)
    clock = FakeClock()
    eng = SessionEngine(adb=None, flows=flows, package="com.example.app",
                        clock=clock.now, sleep=clock.sleep)
    res = eng.run(acct, budget_s=60, rng_seed=42, dry=True)
    assert res.ok()
    assert res.steps[0].kind == "wake"
    assert len(res.steps) > 3