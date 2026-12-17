"""Fakes shared by the pytest suite and the 15-day dry-run simulation."""

from __future__ import annotations

from dataclasses import dataclass, field

from .adb import Adb


class FakeAdb(Adb):
    """A real Adb whose runner is a fake device: records every argv and
    answers boot/size/focus/install questions."""

    def __init__(self, serial: str = "emulator-5554",
                 boot_completed: bool = True,
                 wm: tuple[int, int] = (1080, 2400),
                 installed: set[str] | None = None,
                 focus_map: dict[str, str] | None = None):
        self.boot_completed_flag = boot_completed
        self.wm = wm
        self.installed = set(installed or [])
        self.focus_map = dict(focus_map or {})
        self.calls: list[list[str]] = []
        self.user = 0
        self._focus = "com.android.launcher/.Launcher"
        super().__init__(serial=serial, runner=self._run)

    # runner protocol -----------------------------------------------------
    def _run(self, argv: list[str]) -> str:
        self.calls.append(list(argv))
        if argv[:2] == ["adb", "-s"]:
            args = argv[3:]
        else:
            args = argv[1:]
        cmd = " ".join(args)
        if cmd.startswith("shell "):
            cmd = cmd[len("shell "):]
        if "getprop sys.boot_completed" in cmd:
            return "1\n" if self.boot_completed_flag else "\n"
        if "wm size" in cmd:
            return f"Physical size: {self.wm[0]}x{self.wm[1]}\n"
        if "mCurrentFocus" in cmd:
            return f"  mCurrentFocus=Window{{1 u{self.user} {self._focus}}}\n"
        if "resolve-activity" in cmd:
            parts = cmd.split()
            pkg = parts[parts.index("--brief") - 1] if "--brief" in parts else parts[-1]
            return f"{pkg}/.MainActivity\n"
        if cmd.startswith("am start -n "):
            comp = cmd.split(" -n ")[-1].split()[0]
            self._focus = comp
            return f"Starting: Intent {{ cmp={comp} }}\n"
        if cmd.startswith("am start -a ") and " -p " in cmd:
            self._focus = cmd.split(" -p ")[-1].split()[0] + "/.MainActivity"
            return "Starting: Intent { act=android.intent.action.MAIN }\n"
        if "am start -a android.intent.action.VIEW" in cmd:
            return "Starting: Intent { act=android.intent.action.VIEW }\n"
        if cmd.startswith("pm path "):
            pkg = cmd.split()[-1]
            return f"package:{pkg}\n" if pkg in self.installed else ""
        if cmd == "devices":
            return "List of devices attached\nemulator-5554\tdevice\n"
        if "uiautomator dump" in cmd:
            return ""
        if cmd.startswith("exec-out cat"):
            return _DUMP_XML
        return ""

    # convenience accessors ------------------------------------------------
    def shell_strs(self) -> list[str]:
        return [" ".join(c[3:]) for c in self.calls if len(c) > 3 and c[1:2] == ["-s"]]

    def has(self, substr: str) -> bool:
        return any(substr in c for c in (" ".join(x) for x in self.calls))

    def set_focus(self, component: str) -> None:
        self._focus = component

    def focus(self) -> str:
        return self._focus


_DUMP_XML = (
    '<hierarchy rotation="0">'
    '<node class="android.widget.Button" text="Become a tester" '
    "resource-id=\"\" bounds='[40,1800][1040,1920]' />"
    '<node class="android.widget.Button" text="Apply" bounds=\'[40,1950][1040,2070]\' />'
    "</hierarchy>"
)


class FakeClock:
    """Monotonic seconds; advance() jumps time. Sessions/scheduler poll via now()."""

    def __init__(self, t0: float = 0.0):
        self.t = float(t0)
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeSpawner:
    """Records spawn argvs; hands out Popen-like handles per AVD."""

    def __init__(self):
        self.spawned: list[list[str]] = []

    def __call__(self, argv: list[str]) -> object:
        self.spawned.append(list(argv))
        return _FakePopen(argv)


class _FakePopen:
    def __init__(self, argv: list[str]):
        self.argv = argv
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def wait(self, timeout: int | None = None) -> int:
        self.returncode = 0
        return 0