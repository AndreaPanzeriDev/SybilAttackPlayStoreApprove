from __future__ import annotations

import random

from syringe.humanize import Humanizer
from syringe.flows import FlowError, FlowGraph


def test_tap_jitter_within_bounds_and_clamped():
    hum = Humanizer(random.Random(7))
    for fx, fy in [(0.0, 0.0), (1.0, 1.0), (0.5, 0.5)]:
        for _ in range(200):
            x, y = hum.tap(1080, 2400, fx, fy)
            assert 0 <= x < 1080 and 0 <= y < 2400


def test_tap_jitter_spread():
    hum = Humanizer(random.Random(3))
    xs = {hum.tap(1080, 2400, 0.5, 0.5)[0] for _ in range(50)}
    assert len(xs) > 5  # jitter actually varies


def test_mistap_rate_approx():
    hum = Humanizer(random.Random(11), mistap_rate=0.05)
    hits = sum(1 for _ in range(2000) if hum.mistap(540, 1200, 1080, 2400))
    assert 40 < hits < 160  # ~5% +-noise


def test_dwell_lognormal_band():
    hum = Humanizer(random.Random(5))
    dwells = [hum.dwell() for _ in range(500)]
    assert all(0.2 <= d <= 3.5 for d in dwells)
    assert sum(dwells) / len(dwells) < 3.5


def test_swipe_duration_scales_with_distance():
    hum = Humanizer(random.Random(9))
    short = [hum.swipe_duration(300) for _ in range(100)]
    long_ = [hum.swipe_duration(1800) for _ in range(100)]
    assert sum(long_) / len(long_) > sum(short) / len(short)


# -- flows ---------------------------------------------------------------


def make_graph():
    return FlowGraph.from_yaml({
        "start": "a",
        "screens": {
            "a": {"actions": [
                {"kind": "tap", "fx": 0.5, "fy": 0.5, "weight": 1, "goto": "b"},
                {"kind": "back", "weight": 1},
            ]},
            "b": {"actions": [{"kind": "scroll_down", "weight": 1}]},
        },
    })


def test_flow_validation_errors():
    with pytest_raises(FlowError, "no screens"):
        FlowGraph.from_yaml({"start": "x", "screens": {}})
    with pytest_raises(FlowError, "start screen"):
        FlowGraph.from_yaml({"start": "z", "screens": {"a": {"actions": [{"kind": "tap"}]}}})
    with pytest_raises(FlowError, "no actions"):
        FlowGraph.from_yaml({"start": "a", "screens": {"a": {"actions": []}}})


def pytest_raises(exc, msg):
    import pytest

    class _Ctx:
        def __init__(self_):
            pass

        def __enter__(self_):
            return self_

        def __exit__(self_, et, ev, tb):
            assert et is exc or (et and issubclass(et, exc)), f"wrong error: {et}"
            assert msg in str(ev), f"missing {msg!r} in {ev}"
            return True

    return _Ctx()


def test_pick_weighted_deterministic():
    g = make_graph()
    rng = random.Random(42)
    picks = [g.pick("a", rng).kind for _ in range(200)]
    assert "tap" in picks and "back" in picks  # both reachable
    # determinism: same seed -> same sequence
    picks2 = [make_graph().pick("a", random.Random(42)).kind for _ in range(20)]
    assert picks2 == [g.pick("a", random.Random(42)).kind for _ in range(20)]


def test_walk_respects_gotos():
    g = make_graph()
    trail = g.walk(random.Random(1), 10)
    screens = {s for s, _ in trail}
    assert screens == {"a", "b"}


def test_load_repo_flow_template():
    from pathlib import Path

    g = FlowGraph.load(Path(__file__).resolve().parent.parent / "flows" / "app-flows.yaml")
    assert g.start == "home"
    assert set(g.screens) == {"home", "main", "feed", "detail"}
    assert 0 < g.ambient_background_prob < 1