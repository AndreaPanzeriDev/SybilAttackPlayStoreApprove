from __future__ import annotations

from datetime import date

from syringe.adb import Adb
from syringe.enroll import enroll, find_tester_button
from syringe.fakes import FakeAdb, FakeClock, _DUMP_XML


def test_find_tester_button():
    point = find_tester_button(_DUMP_XML)
    assert point == ((40 + 1040) // 2, (1800 + 1920) // 2)


def test_find_button_english_variants():
    xml = '<node text="Become a tester" bounds=\'[10,20][30,40]\'/>'
    assert find_tester_button(xml) == (20, 30)


def test_find_button_italian():
    xml = '<node text="Diventa tester" bounds=\'[0,0][10,10]\'/>'
    assert find_tester_button(xml) == (5, 5)


def test_find_button_absent():
    xml = '<node text="Sign in" bounds=\'[0,0][10,10]\'/>'
    assert find_tester_button(xml) is None


class EnrollAdb(FakeAdb):
    """Answers the opt-in page dump; flips installed on demand."""

    def __init__(self, installed_after_tap=True):
        super().__init__()
        self.installed_after_tap = installed_after_tap

    def __call__(self, argv):
        out = super().__call__(argv)
        joined = " ".join(argv)
        if "am start -a android.intent.action.VIEW" in joined:
            self._page_opened = True
        return out

    def uiautomator_dump(self):
        return _DUMP_XML

    def tap(self, x, y, user=None):
        out = super().tap(x, y, user=user)
        if self.installed_after_tap:
            self.installed.add("com.example.app")
        return out


def test_enroll_happy_path(cfg):
    adb = EnrollAdb()
    clock = FakeClock(t0=1000.0)
    res = enroll(cfg, adb, "tester-01", poll_s=600, sleep=clock.sleep, clock=clock.now)
    assert res.installed
    assert res.tapped is not None
    assert "play.google.com/apps/testing" in " ".join(adb.shell_strs())


def test_enroll_no_button_manual_fallback(cfg):
    class NoButton(EnrollAdb):
        def uiautomator_dump(self):
            return '<node text="Sign in" bounds=\'[0,0][10,10]\'/>'

        def tap(self, x, y, user=None):
            return ""

    adb = NoButton()
    clock = FakeClock()
    # install after the manual confirm -> poll should catch it on 3rd sleep
    calls = {"n": 0}
    orig = clock.sleep

    def sleep_then_install(s):
        orig(s)
        calls["n"] += 1
        if calls["n"] >= 3:
            adb.installed.add("com.example.app")

    res = enroll(cfg, adb, "tester-02", poll_s=600, sleep=sleep_then_install, clock=clock.now)
    assert res.tapped is None
    assert "manually" in res.detail
    assert res.installed


def test_enroll_timeout(cfg):
    class Never(EnrollAdb):
        def tap(self, x, y, user=None):
            return ""  # manual, never confirmed

    adb = Never()
    clock = FakeClock()
    res = enroll(cfg, adb, "tester-03", poll_s=30, sleep=clock.sleep, clock=clock.now)
    assert not res.installed
    assert "timeout" in res.detail