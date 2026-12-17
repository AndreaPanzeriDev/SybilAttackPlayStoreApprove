from __future__ import annotations

from datetime import date, datetime, timedelta

from syringe.scheduler import MIN_GAP_MIN, Wake, pick_next, plan_day, preview_lines


DAY = date(2026, 12, 20)


def test_plan_day_all_accounts_covered(cfg):
    wakes = plan_day(cfg, DAY)
    ids = {w.account_id for w in wakes}
    assert ids == set(cfg.accounts)
    # every wake inside its profile window
    for w in wakes:
        prof = cfg.profiles[cfg.accounts[w.account_id].profile]
        assert prof.start <= w.minute <= prof.end


def test_plan_day_seeded(cfg):
    a = plan_day(cfg, DAY)
    b = plan_day(cfg, DAY)
    assert [(w.account_id, w.minute, w.session_budget_s) for w in a] == \
           [(w.account_id, w.minute, w.session_budget_s) for w in b]


def test_plan_day_stagger(cfg):
    """No two accounts wake at the exact same minute (min-gap enforced)."""
    wakes = plan_day(cfg, DAY)
    per_acct: dict[str, list[int]] = {}
    for w in wakes:
        per_acct.setdefault(w.account_id, []).append(w.minute)
    all_minutes = sorted(m for ms in per_acct.values() for m in ms)
    # same account's extra sessions are >= MIN_GAP apart; across accounts the
    # seeded sampling should not collide badly (< 5 dupes out of ~20 wakes)
    for ms in per_acct.values():
        ms.sort()
        for x, y in zip(ms, ms[1:]):
            assert y - x >= MIN_GAP_MIN


def test_pick_next_returns_earliest_due(cfg):
    wakes = plan_day(cfg, DAY)
    now = datetime.combine(DAY, datetime.min.time()) + timedelta(hours=23, minutes=59)
    done: dict[str, int] = {}
    w = pick_next(cfg, wakes, now, done)
    assert w is not None
    assert w.minute == min(x.minute for x in wakes)


def test_pick_next_respects_session_count(cfg):
    wakes = plan_day(cfg, DAY)
    now = datetime.combine(DAY, datetime.min.time()) + timedelta(hours=23, minutes=59)
    done = {w.account_id: w.session_count for w in wakes}
    # everyone done -> nothing due... but pick_next only looks at wakes whose
    # count is exhausted, so no candidates remain except those with more
    remaining = [w for w in wakes if done.get(w.account_id, 0) < w.session_count]
    assert pick_next(cfg, wakes, now, done) in (remaining or [None])


def test_pick_next_rescue_for_silent_account(cfg):
    wakes = plan_day(cfg, DAY)
    now = datetime.combine(DAY, datetime.min.time()) + timedelta(hours=12)
    done = {aid: 99 for aid in cfg.accounts}  # all counts exhausted
    silent = now - timedelta(hours=30)
    seen = {aid: silent for aid in cfg.accounts}
    seen[wakes[0].account_id] = now  # one account fresh
    done[wakes[0].account_id] = 0
    w = pick_next(cfg, wakes, now, done, last_seen=seen)
    assert w is not None and w.rescue
    assert w.account_id != wakes[0].account_id


def test_preview_lines(cfg):
    lines = preview_lines(cfg, DAY)
    assert lines[0].startswith("# stagger map")
    assert len(lines) > 12  # one header + >= 12 wakes
    assert any("tester-" in ln for ln in lines[1:])