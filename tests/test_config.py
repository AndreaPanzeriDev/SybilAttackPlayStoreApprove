from __future__ import annotations

from pathlib import Path

import pytest

from syringe.config import (
    ConfigError,
    fmt_hhmm,
    load_config,
    parse_hhmm,
    resolve_device,
)
from syringe.emulator import serial_tag_for


def test_parse_hhmm():
    assert parse_hhmm("06:30") == 390
    assert parse_hhmm("23:59") == 1439
    assert parse_hhmm("00:00") == 0
    assert fmt_hhmm(390) == "06:30"


@pytest.mark.parametrize("bad", ["6.30", "24:00", "12:60", "noon", ""])
def test_parse_hhmm_rejects(bad):
    with pytest.raises(ConfigError):
        parse_hhmm(bad)


def test_load_config(cfg, config_dir):
    assert len(cfg.accounts) == 12
    assert len(cfg.devices) == 12
    assert len(cfg.profiles) == 4
    assert cfg.package == "com.example.app"
    assert cfg.slot.boot_timeout_s == 240
    assert cfg.slot.hard_cap_s == 1500
    # every account points at a real device + profile
    for acct in cfg.accounts.values():
        assert acct.device in cfg.devices
        assert acct.profile in cfg.profiles


def test_profiles_parsed(cfg):
    p = cfg.profiles["morning"]
    assert p.start == parse_hhmm("06:30")
    assert p.end == parse_hhmm("10:30")
    assert (p.sessions_min, p.sessions_max) == (1, 3)
    assert p.timezone == "Europe/Rome"


def test_ports_unique(cfg):
    ports = [d.console_port for d in cfg.device_list]
    assert len(ports) == len(set(ports))
    assert sorted(ports)[0] == 5554


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="missing config"):
        load_config(tmp_path)


def test_unknown_device_ref(tmp_path):
    import shutil

    dst = tmp_path / "config"
    dst.mkdir()
    for name in ("syringe", "accounts", "devices"):
        shutil.copy(Path(__file__).resolve().parent.parent / "config" / f"{name}.example.yaml",
                    dst / f"{name}.yaml")
    text = (dst / "accounts.yaml").read_text().replace("device: emulator-01", "device: nope-01")
    (dst / "accounts.yaml").write_text(text)
    with pytest.raises(ConfigError, match="unknown device"):
        load_config(dst)


def test_resolve_device_backfills_serialno(cfg):
    dev = cfg.device_for("tester-01")
    assert dev.serialno == ""
    acct, dev2 = resolve_device(cfg, "tester-01")
    assert dev2.serialno == serial_tag_for("emulator-01")
    assert acct.id == "tester-01"


def test_serial_tag_unique_per_device(cfg):
    tags = {serial_tag_for(d.id) for d in cfg.device_list}
    assert len(tags) == len(cfg.device_list)
    assert all(t.startswith("SYR") and len(t) == 11 for t in tags)


def test_opt_in_url(cfg):
    url = cfg.opt_in_url()
    assert url == "https://play.google.com/apps/testing/com.example.app"
    assert "real.pkg" in cfg.opt_in_url("real.pkg")