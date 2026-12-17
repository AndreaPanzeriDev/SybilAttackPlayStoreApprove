from __future__ import annotations

from pathlib import Path

import pytest

from syringe.config import AvdDefaults
from syringe.emulator import EmulatorCtl, EmulatorError, serial_tag_for
from syringe.fakes import FakeSpawner


class RunRecorder:
    def __init__(self, out: dict[str, str] | None = None):
        self.calls: list[list[str]] = []
        self.out = out or {}

    def __call__(self, argv):
        self.calls.append(list(argv))
        joined = " ".join(str(a) for a in argv)
        for k, v in self.out.items():
            if k in joined:
                return v
        return ""


def make_cfg(tmp_path: Path) -> AvdDefaults:
    return AvdDefaults(sdk_home=str(tmp_path), image="system-images;android-34;google_apis_playstore;x86_64")


class FakeDev:
    id = "emulator-01"
    console_port = 5554
    avd_name = "tester-01"
    serialno = ""


def test_list_avds(tmp_path):
    r = RunRecorder(out={"-list-avds": "smoke-01\ntester-01\n"})
    # emulator binary must exist for list_avds
    (tmp_path / "emulator").mkdir(parents=True)
    (tmp_path / "emulator" / "emulator").write_text("#!/bin/sh\n")
    ctl = EmulatorCtl(avd=make_cfg(tmp_path), runner=r)
    assert ctl.list_avds() == ["smoke-01", "tester-01"]


def test_list_avds_missing_binary(tmp_path):
    ctl = EmulatorCtl(avd=make_cfg(tmp_path), runner=RunRecorder())
    with pytest.raises(EmulatorError, match="not found"):
        ctl.list_avds()


def test_create_avd_argv(tmp_path):
    r = RunRecorder()
    ctl = EmulatorCtl(avd=make_cfg(tmp_path), runner=r)
    ctl.create_avd("tester-01")
    argv = [str(a) for a in r.calls[0]]
    assert argv[:3] == [str(tmp_path / "cmdline-tools/latest/bin/avdmanager"), "create", "avd"]
    assert "-n" in argv and "tester-01" in argv
    assert "system-images;android-34;google_apis_playstore;x86_64" in argv
    assert "--force" in argv


def test_boot_args_verified_flags(tmp_path):
    r = RunRecorder()
    ctl = EmulatorCtl(avd=make_cfg(tmp_path), runner=r)
    dev = FakeDev()
    dev.serialno = serial_tag_for(dev.id)
    argv = ctl.boot_args(dev)
    joined = " ".join(argv)
    for flag in ("-no-window", "-no-audio", "-no-boot-anim", "-no-snapshot",
                 "-gpu", "swiftshader_indirect"):
        assert flag in joined
    assert "-ports 5554,5555" in joined
    assert f"ro.serialno={serial_tag_for('emulator-01')}" in joined


def test_boot_args_serialno_unique_across_fleet(tmp_path):
    r = RunRecorder()
    ctl = EmulatorCtl(avd=make_cfg(tmp_path), runner=r)
    tags = set()
    for i in range(12):
        dev = FakeDev()
        dev.id = f"emulator-{i+1:02d}"
        dev.console_port = 5554 + 2 * i
        argv = ctl.boot_args(dev)
        tags.add([a for a in argv if a.startswith("ro.serialno=")][0])
    assert len(tags) == 12


def test_boot_spawns(tmp_path):
    spawner = FakeSpawner()
    ctl = EmulatorCtl(avd=make_cfg(tmp_path), runner=RunRecorder(), spawn=spawner)
    dev = FakeDev()
    dev.serialno = serial_tag_for(dev.id)
    proc = ctl.boot(dev)
    assert spawner.spawned and spawner.spawned[0][1] == "-avd"
    assert proc.poll() is None


def test_install_image_verifies_first(tmp_path):
    r = RunRecorder(out={
        "--list": "system-images;android-34;google_apis_playstore;x86_64 | google_apis_playstore\n",
    })
    ctl = EmulatorCtl(avd=make_cfg(tmp_path), runner=r)
    ctl.install_image("system-images;android-34;google_apis_playstore;x86_64")
    assert len(r.calls) == 2
    assert "--list" in " ".join(r.calls[0])
    with pytest.raises(EmulatorError, match="not in sdkmanager"):
        ctl.install_image("system-images;android-99;google_apis_playstore;x86_64")