from __future__ import annotations

from datetime import date, timedelta

from syringe.tracker import Tracker, streak_upto


def test_opt_in_roundtrip(tmp_path):
    t = Tracker(tmp_path / "s.db")
    t.record_opt_in("tester-01", date(2026, 1, 5))
    assert t.opt_in_date("tester-01") == date(2026, 1, 5)
    t.record_opt_in("tester-01", date(2026, 1, 6))  # upsert
    assert t.opt_in_date("tester-01") == date(2026, 1, 6)


def test_streak_upto_consecutive(tmp_path):
    t = Tracker(tmp_path / "s.db")
    opt_in = date(2026, 1, 1)
    t.record_opt_in("a", opt_in)
    for i in range(15):
        t.record_session("a", opt_in + timedelta(days=i), duration_s=300,
                         actions=10, seed=1)
    assert t.streak("a", opt_in + timedelta(days=14)) == 15


def test_streak_gap_resets(tmp_path):
    t = Tracker(tmp_path / "s.db")
    opt_in = date(2026, 1, 1)
    t.record_opt_in("a", opt_in)
    for i in (0, 1, 2, 5, 6):  # gap at days 3-4
        t.record_session("a", opt_in + timedelta(days=i), duration_s=300,
                         actions=10, seed=1)
    today = opt_in + timedelta(days=6)
    assert t.streak("a", today) == 2  # days 5,6 only


def test_streak_floored_at_opt_in(tmp_path):
    active = {date(2026, 1, 1) + timedelta(days=i) for i in range(5)}
    today = date(2026, 1, 6)
    assert streak_upto(active, opt_in=date(2026, 1, 3), today=today) == 3


def test_streak_no_opt_in(tmp_path):
    t = Tracker(tmp_path / "s.db")
    assert t.streak("ghost", date(2026, 1, 10)) == 0


def test_readiness_gate_12_of_12(tmp_path):
    t = Tracker(tmp_path / "s.db")
    today = date(2026, 1, 20)
    opt_in = today - timedelta(days=19)
    for i in range(12):
        aid = f"tester-{i+1:02d}"
        t.record_opt_in(aid, opt_in)
        for d in range(14):
            t.record_session(aid, today - timedelta(days=13 - d),
                             duration_s=300, actions=10, seed=d)
    rd = t.readiness(today, required_testers=12, required_days=14)
    assert rd.ready_count == 12
    assert rd.gate_passed == 12
    assert not rd.not_ready


def test_readiness_recent_opt_in_blocks(tmp_path):
    t = Tracker(tmp_path / "s.db")
    today = date(2026, 1, 20)
    for i in range(12):
        aid = f"tester-{i+1:02d}"
        t.record_opt_in(aid, today - timedelta(days=5))  # too recent
        for d in range(5):
            t.record_session(aid, today - timedelta(days=4 - d),
                             duration_s=300, actions=10, seed=d)
    rd = t.readiness(today)
    assert rd.ready_count == 0
    assert all("opt-in too recent" in r for _, r in rd.not_ready)


def test_sessions_today_and_last_days(tmp_path):
    t = Tracker(tmp_path / "s.db")
    d0 = date(2026, 1, 10)
    t.record_session("a", d0, 300, 10, 1)
    t.record_session("a", d0, 300, 10, 2)
    t.record_session("a", d0 - timedelta(days=1), 300, 10, 3)
    assert t.sessions_today("a", d0) == 2
    assert t.sessions_last_days("a", d0, days=7) == 3


def test_last_seen_map(tmp_path):
    from datetime import datetime

    t = Tracker(tmp_path / "s.db")
    d0 = date(2026, 1, 10)
    t.record_session("a", d0, 300, 10, 1,
                     started_at=datetime(2026, 1, 10, 8, 30))
    t.record_session("b", d0, 300, 10, 1,
                     started_at=datetime(2026, 1, 10, 21, 0))
    m = t.last_seen_map()
    assert m["a"].hour == 8 and m["b"].hour == 21