"""Thin adb driver with an injectable runner (so tests can record commands)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Callable

Runner = Callable[[list[str]], str]


class AdbError(RuntimeError):
    pass


def default_runner(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    out = proc.stdout
    if proc.returncode != 0 and not out.strip():
        raise AdbError(f"{' '.join(cmd)} -> rc={proc.returncode}: {proc.stderr.strip()[:400]}")
    return out


def make_runner(binary: str) -> Runner:
    """Runner that swaps the leading 'adb' for an explicit binary path."""
    binary = str(Path(binary).expanduser())

    def run(cmd: list[str]) -> str:
        if cmd and cmd[0] == "adb":
            cmd = [binary, *cmd[1:]]
        return default_runner(cmd)

    return run


_SIZE_RE = re.compile(r"(\d+)\s*x\s*(\d+)")


def parse_wm_size(output: str) -> tuple[int, int]:
    m = _SIZE_RE.search(output)
    if not m:
        raise AdbError(f"cannot parse wm size from {output!r}")
    return int(m.group(1)), int(m.group(2))


def parse_bounds(attrs: str) -> tuple[int, int, int, int]:
    """Parse bounds='[x1,y1][x2,y2]' from a uiautomator node."""
    m = re.search(r"bounds='\[(\d+),(\d+)\]\[(\d+),(\d+)\]'", attrs)
    if not m:
        raise AdbError(f"cannot parse bounds from {attrs!r}")
    return tuple(int(g) for g in m.groups())  # type: ignore[return-value]


class Adb:
    def __init__(self, serial: str | None = None, runner: Runner = default_runner):
        self.serial = serial
        self.runner = runner
        self._activity_cache: dict[tuple[str, int], str] = {}

    # -- plumbing -------------------------------------------------------
    def _prefix(self, serial: str | None) -> list[str]:
        s = serial or self.serial
        return ["adb", "-s", s] if s else ["adb"]

    def raw(self, *args: str, serial: str | None = None) -> str:
        return self.runner([*self._prefix(serial), *args])

    def shell(self, command: str, serial: str | None = None, user: int | None = None) -> str:
        if user is not None:
            command = f"{command} --user {user}"
        return self.raw("shell", command, serial=serial)

    # -- state ----------------------------------------------------------
    def devices(self) -> list[tuple[str, str]]:
        out = self.raw("devices")
        result = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2:
                result.append((parts[0], parts[1]))
        return result

    def wait_for_device(self, timeout_s: int = 120) -> None:
        try:
            self.raw("wait-for-device")
        except Exception:
            raise AdbError(f"{self.serial}: wait-for-device timed out after {timeout_s}s")

    def boot_completed(self, timeout_s: int = 240) -> bool:
        """Poll sys.boot_completed until '1' or timeout. Returns success."""
        import time

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            out = self.shell("getprop sys.boot_completed").strip()
            if out == "1":
                return True
            time.sleep(3)
        return False

    def prop(self, name: str) -> str:
        return self.shell(f"getprop {name}").strip()

    def wm_size(self) -> tuple[int, int]:
        return parse_wm_size(self.shell("wm size"))

    def current_focus(self) -> str:
        out = self.shell("dumpsys window windows 2>/dev/null | grep -m1 mCurrentFocus")
        m = re.search(r"mCurrentFocus=Window\{[^ ]+ ([^}/]+)", out)
        return m.group(1) if m else out.strip()

    def launch(self, package: str, user: int | None = None, component: str | None = None) -> str:
        """Launch an app.

        Without a component, uses the action-based form (MAIN/LAUNCHER -p pkg)
        which the shell resolves itself — ``cmd package resolve-activity
        --brief`` dumps the full package record on some API levels instead.
        """
        if component:
            cmd = f"am start -n {component}"
        else:
            cmd = (f"am start -a android.intent.action.MAIN "
                   f"-c android.intent.category.LAUNCHER -p {package}")
        return self.shell(cmd, user=user)

    def _resolve_activity(self, package: str, user: int | None = None) -> str:
        cmd = (
            f"cmd package resolve-activity "
            f"-a android.intent.action.MAIN -c android.intent.category.LAUNCHER "
            f"{package} --brief"
        )
        out = self.shell(cmd, user=user).strip()
        if "/" in out and "\n" not in out:
            return out
        raise AdbError(f"cannot resolve launcher activity for {package}: {out!r}")

    def open_url(self, url: str, user: int | None = None) -> str:
        return self.shell(f"am start -a android.intent.action.VIEW -d '{url}'", user=user)

    def keyevent(self, code: str, user: int | None = None) -> str:
        return self.shell(f"input keyevent {code}", user=user)

    def tap(self, x: int, y: int, user: int | None = None) -> str:
        return self.shell(f"input tap {x} {y}", user=user)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int, user: int | None = None) -> str:
        return self.shell(f"input swipe {x1} {y1} {x2} {y2} {duration_ms}", user=user)

    def text(self, value: str, user: int | None = None) -> str:
        return self.shell(f"input text '{value}'", user=user)

    def home(self, user: int | None = None) -> str:
        return self.keyevent("KEYCODE_HOME", user=user)

    def back(self, user: int | None = None) -> str:
        return self.keyevent("KEYCODE_BACK", user=user)

    def wake(self, user: int | None = None) -> str:
        return self.keyevent("KEYCODE_WAKEUP", user=user)

    def pm_path(self, package: str, user: int | None = None) -> str:
        return self.shell(f"pm path {package}", user=user).strip()

    def is_installed(self, package: str, user: int | None = None) -> bool:
        return bool(self.pm_path(package, user=user))

    def install(self, apk: str) -> str:
        return self.raw("install", "-r", "-g", apk, serial=self.serial)

    def screenshot(self, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        cmd = [*self._prefix(self.serial), "exec-out", "screencap", "-p"]
        with open(dest, "wb") as fh:
            subprocess.run(cmd, stdout=fh, check=False, timeout=60)
        return dest

    def uiautomator_dump(self) -> str:
        self.shell("uiautomator dump /sdcard/window_dump.xml >/dev/null 2>&1")
        return self.raw("exec-out", "cat", "/sdcard/window_dump.xml")

    # -- emulator console --------------------------------------------------
    def emu(self, command: str) -> str:
        """Emulator console command (e.g. 'kill')."""
        return self.raw("emu", command)

    def kill(self) -> None:
        try:
            self.emu("kill")
        except AdbError:
            pass  # device may already be gone