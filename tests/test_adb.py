from __future__ import annotations

import pytest

from syringe.adb import Adb, parse_bounds, parse_wm_size
from syringe.fakes import FakeAdb, _DUMP_XML


class RecordingRunner:
    """Records argvs, returns canned answers."""

    def __init__(self, answers: dict[str, str] | None = None):
        self.calls: list[list[str]] = []
        self.answers = answers or {}

    def __call__(self, argv: list[str]) -> str:
        self.calls.append(list(argv))
        joined = " ".join(argv)
        for key, val in self.answers.items():
            if key in joined:
                return val
        return ""


def test_shell_serial_prefix():
    r = RecordingRunner()
    adb = Adb(serial="emulator-5554", runner=r)
    adb.shell("getprop ro.build.version.sdk")
    assert r.calls[0] == ["adb", "-s", "emulator-5554", "shell", "getprop ro.build.version.sdk"]


def test_shell_user_appends():
    r = RecordingRunner()
    adb = Adb(serial="emulator-5554", runner=r)
    adb.shell("pm path com.x", user=10)
    assert "--user 10" in r.calls[0][-1]


def test_wm_size_parse():
    assert parse_wm_size("Physical size: 1080x2400") == (1080, 2400)
    with pytest.raises(Exception):
        parse_wm_size("garbage")


def test_bounds_parse():
    assert parse_bounds("x bounds='[40,1800][1040,1920]' y") == (40, 1800, 1040, 1920)


def test_gestures_and_keys():
    r = RecordingRunner()
    adb = Adb(serial="emu-1", runner=r)
    adb.tap(100, 200)
    adb.swipe(10, 20, 30, 40, 350)
    adb.text("hello world")
    adb.keyevent("KEYCODE_HOME")
    adb.wake()
    tails = [" ".join(c[-1:]) for c in r.calls]
    assert "input tap 100 200" in tails
    assert "input swipe 10 20 30 40 350" in tails
    assert "input text 'hello world'" in tails
    assert "input keyevent KEYCODE_HOME" in tails
    assert "input keyevent KEYCODE_WAKEUP" in tails


def test_launch_action_form():
    r = RecordingRunner()
    adb = Adb(serial="emu-1", runner=r)
    adb.launch("com.x")
    assert "am start -a android.intent.action.MAIN" in " ".join(r.calls[-1])
    assert "-p com.x" in " ".join(r.calls[-1])
    adb.launch("com.x", component="com.x/.MainActivity")
    assert "am start -n com.x/.MainActivity" in " ".join(r.calls[-1])


def test_resolve_activity_still_available():
    r = RecordingRunner(answers={"resolve-activity": "com.x/.MainActivity\n"})
    adb = Adb(serial="emu-1", runner=r)
    assert adb._resolve_activity("com.x") == "com.x/.MainActivity"


def test_open_url_and_pm_path():
    r = RecordingRunner()
    adb = Adb(serial="emu-1", runner=r)
    adb.open_url("https://play.google.com/apps/testing/com.x")
    adb.pm_path("com.x")
    joined = " ".join(" ".join(c) for c in r.calls)
    assert "android.intent.action.VIEW" in joined
    assert "pm path com.x" in joined


def test_devices_listing():
    r = RecordingRunner(answers={"devices": "List of devices attached\nemulator-5554\tdevice\nemulator-5556\toffline\n"})
    adb = Adb(runner=r)
    assert adb.devices() == [("emulator-5554", "device"), ("emulator-5556", "offline")]


def test_emu_kill():
    r = RecordingRunner()
    adb = Adb(serial="emu-1", runner=r)
    adb.kill()
    assert r.calls[-1][-2:] == ["emu", "kill"]


def test_fake_adb_boot_and_focus():
    f = FakeAdb()
    assert f.boot_completed() is True
    assert f.wm_size() == (1080, 2400)
    f.launch("com.example.app")
    assert "com.example.app/.MainActivity" in f.focus()
    assert f.is_installed("com.example.app") is False
    f.installed.add("com.example.app")
    assert f.is_installed("com.example.app") is True


def test_fake_adb_dump_has_button():
    f = FakeAdb()
    xml = f.uiautomator_dump()
    assert "Become a tester" in xml
    assert parse_bounds(xml) == (40, 1800, 1040, 1920)