from __future__ import annotations

import json
from datetime import date

from syringe.simulate import simulate


def test_simulate_15_days_reaches_gate(cfg, flows, tmp_path):
    result = simulate(cfg, flows, days=15, seed=42, out_dir=tmp_path / "sim")
    assert result["sessions"] > 12 * 14  # many sessions over the window
    assert result["ready"] == 12, result["report_md"]
    assert result["gate"] is True
    # artifacts exist
    p = tmp_path / "sim"
    assert (p / "sessions-42.jsonl").exists()
    assert (p / "report-42.md").exists()
    rows = [json.loads(ln) for ln in (p / "sessions-42.jsonl").read_text().splitlines()]
    assert len(rows) == result["sessions"]
    assert all(r["error"] == "" for r in rows)


def test_simulate_staggered_spawns(cfg, flows, tmp_path):
    simulate(cfg, flows, days=3, seed=7, out_dir=tmp_path / "sim")
    rows = [json.loads(ln)
            for ln in (tmp_path / "sim" / "sessions-7.jsonl").read_text().splitlines()]
    per_day: dict[str, set[str]] = {}
    for r in rows:
        per_day.setdefault(r["day"], set()).add(r["wake"])
    # each simulated day spreads accounts across many distinct wake minutes
    for day, minutes in per_day.items():
        assert len(minutes) >= 8, f"{day}: only {len(minutes)} distinct wakes"


def test_simulate_report_marks_ready(cfg, flows, tmp_path):
    result = simulate(cfg, flows, days=15, seed=42, out_dir=tmp_path / "sim")
    md = result["report_md"]
    assert "GATE: READY" in md
    assert md.count("| READY |") >= 12