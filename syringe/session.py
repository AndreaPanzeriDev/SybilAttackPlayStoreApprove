"""Session engine: wake -> unlock -> launch -> humanized flow walk -> kill-agnostic.

Budget-guarded: every step checks elapsed time (via an injected clock) so a
session never overruns the slot's hard cap. Ambient actions (backgrounding,
Play Store visit, home) are rolled between flow actions.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .adb import Adb, AdbError
from .config import Account
from .flows import Action, FlowGraph
from .humanize import Humanizer

Clock = Callable[[], float]
Sleeper = Callable[[float], None]


class SessionError(RuntimeError):
    pass


@dataclass
class Step:
    t: float           # seconds into the session
    screen: str
    kind: str
    detail: str = ""


@dataclass
class SessionResult:
    account_id: str
    seed: int
    budget_s: float
    duration_s: float
    steps: list[Step] = field(default_factory=list)
    error: str = ""

    @property
    def actions(self) -> int:
        return sum(1 for s in self.steps if s.kind not in ("launch", "wake", "error"))

    def ok(self) -> bool:
        return not self.error


def default_clock() -> float:
    return time.monotonic()


class SessionEngine:
    def __init__(
        self,
        adb: Adb,
        flows: FlowGraph,
        package: str,
        user: int | None = None,
        clock: Clock = default_clock,
        sleep: Sleeper = time.sleep,
        state_dir: str | Path = "state",
    ):
        self.adb = adb
        self.flows = flows
        self.package = package
        self.user = user
        self.clock = clock
        self.sleep = sleep
        self.state_dir = Path(state_dir)

    def run(self, account: Account, budget_s: float, rng_seed: int,
            dry: bool = False, screenshot_on_error: bool = True) -> SessionResult:
        t0 = self.clock()
        rng = random.Random(f"{account.id}:{rng_seed}")
        hum = Humanizer(rng)
        res = SessionResult(account_id=account.id, seed=rng_seed, budget_s=budget_s, duration_s=0.0)

        def elapsed() -> float:
            return self.clock() - t0

        def log(screen: str, kind: str, detail: str = "") -> None:
            res.steps.append(Step(t=round(elapsed(), 1), screen=screen, kind=kind, detail=detail))

        if dry:
            self._dry_steps = res.steps
            try:
                log("-", "wake", "dry-run")
                self._dry_walk(account, budget_s, rng, hum, log, elapsed)
            except (SessionError, AdbError) as exc:
                res.error = str(exc)
                log("system", "error", res.error)
        else:
            w, h = self.adb.wm_size()
            try:
                log("system", "wake", "KEYCODE_WAKEUP")
                self.adb.wake(user=self.user)
                self.sleep(1.2)
                # Unlock swipe (no PIN on test emulators).
                self.adb.swipe(w // 2, int(h * 0.78), w // 2, int(h * 0.25), 420, user=self.user)
                self.sleep(1.5)
                log("system", "launch", self.package)
                self.adb.launch(self.package, user=self.user)
                self.sleep(rng.uniform(2.0, 4.5))
                self._walk(account, budget_s, rng, hum, w, h, log, elapsed)
            except (SessionError, AdbError) as exc:
                res.error = str(exc)
                log("system", "error", res.error)
                if screenshot_on_error:
                    dest = self.state_dir / "screens" / f"{account.id}-fail-{int(t0)}.png"
                    try:
                        self.adb.screenshot(dest)
                    except Exception:
                        pass

        res.duration_s = round(elapsed(), 1)
        return res

    # -- inner loops --------------------------------------------------------
    def _over(self, budget_s: float, elapsed: Callable[[], float]) -> bool:
        return elapsed() >= budget_s

    def _ambient(self, rng: random.Random, w: int, h: int, log) -> float:
        """Roll ambient side-trips. Returns sleep seconds spent."""
        roll = rng.random()
        if roll < self.flows.ambient_background_prob:
            log("ambient", "background", "home + idle")
            self.adb.home(user=self.user)
            idle = rng.uniform(20.0, 90.0)
            self.sleep(idle)
            self.adb.launch(self.package, user=self.user)
            back = rng.uniform(1.5, 4.0)
            self.sleep(back)
            return idle + back
        if roll < self.flows.ambient_background_prob + self.flows.ambient_playstore_prob:
            log("ambient", "playstore", "com.android.vending launch")
            self.adb.shell("am start -n com.android.vending/com.google.android.finsky.activities.MainActivity",
                           user=self.user)
            dwell = rng.uniform(4.0, 12.0)
            self.sleep(dwell)
            self.adb.launch(self.package, user=self.user)
            back = rng.uniform(1.5, 3.5)
            self.sleep(back)
            return dwell + back
        if roll < self.flows.ambient_background_prob + self.flows.ambient_playstore_prob + self.flows.ambient_home_prob:
            log("ambient", "home", "wander to launcher")
            self.adb.home(user=self.user)
            dwell = rng.uniform(3.0, 10.0)
            self.sleep(dwell)
            self.adb.launch(self.package, user=self.user)
            back = rng.uniform(1.0, 3.0)
            self.sleep(back)
            return dwell + back
        return 0.0

    def _walk(self, account, budget_s, rng, hum, w, h, log, elapsed) -> None:
        keys = list(self.flows.screens)
        idx = keys.index(self.flows.start)
        guard = 0
        while not self._over(budget_s, elapsed) and guard < 500:
            guard += 1
            cur = keys[idx]
            action = self.flows.pick(cur, rng)
            self._do_action(action, cur, rng, hum, w, h, log)
            if self._over(budget_s, elapsed):
                break
            # between-action: reading dwell + ambient roll
            self.sleep(hum.read_dwell())
            spent = self._ambient(rng, w, h, log)
            if spent and self._over(budget_s, elapsed):
                break
            if action.goto and action.goto in self.flows.screens:
                idx = keys.index(action.goto)
            else:
                idx = (idx + 1) % len(keys)

    def _do_action(self, action, screen, rng, hum, w, h, log) -> None:
        if action.kind == "tap":
            x, y = hum.tap(w, h, action.fx, action.fy)
            miss = hum.mistap(x, y, w, h)
            if miss:
                log(screen, "tap", f"{miss[0]},{miss[1]} (miss)")
                self.adb.tap(miss[0], miss[1], user=self.user)
                self.sleep(rng.uniform(0.4, 1.1))
                self.adb.tap(x, y, user=self.user)  # correct
            else:
                log(screen, "tap", f"{x},{y}")
                self.adb.tap(x, y, user=self.user)
            self.sleep(hum.dwell())
        elif action.kind == "scroll_down":
            dur = hum.swipe_duration(int(h * 0.55))
            log(screen, "scroll_down", f"{dur}ms")
            self.adb.swipe(w // 2, int(h * 0.75), w // 2, int(h * 0.28), dur, user=self.user)
            self.sleep(hum.dwell())
        elif action.kind == "scroll_up":
            dur = hum.swipe_duration(int(h * 0.45))
            log(screen, "scroll_up", f"{dur}ms")
            self.adb.swipe(w // 2, int(h * 0.35), w // 2, int(h * 0.68), dur, user=self.user)
            self.sleep(hum.dwell())
        elif action.kind == "back":
            log(screen, "back", "")
            self.adb.back(user=self.user)
            self.sleep(rng.uniform(0.8, 2.0))
        elif action.kind == "home":
            log(screen, "home", "")
            self.adb.home(user=self.user)
            self.sleep(rng.uniform(1.0, 3.0))
            self.adb.launch(self.package, user=self.user)
            self.sleep(rng.uniform(1.5, 3.5))
        elif action.kind == "text":
            log(screen, "text", action.text[:24])
            self.adb.text(action.text, user=self.user)
            self.sleep(rng.uniform(0.5, 1.5))
        elif action.kind == "open_app":
            log(screen, "open_app", action.text or self.package)
            self.adb.launch(action.text or self.package, user=self.user)
            self.sleep(rng.uniform(2.0, 4.0))
        elif action.kind == "wait":
            self.sleep(action.wait_s)
            log(screen, "wait", f"{action.wait_s}s")
        else:  # unknown kinds are inert
            log(screen, action.kind, "")
            self.sleep(hum.dwell())

    def _dry_walk(self, account, budget_s, rng, hum, log, elapsed) -> None:
        """Deterministic dry run: same walk, no device, virtual time."""
        keys = list(self.flows.screens)
        idx = keys.index(self.flows.start)
        t = 0.0
        guard = 0
        while t < budget_s and guard < 500:
            guard += 1
            cur = keys[idx]
            action = self.flows.pick(cur, rng)
            res_steps = self._dry_steps
            res_steps.append(Step(t=round(t, 1), screen=cur, kind=action.kind,
                                  detail=action.goto or ""))
            t += hum.read_dwell() + hum.dwell()
            roll = rng.random()
            if roll < self.flows.ambient_background_prob:
                res_steps.append(Step(t=round(t, 1), screen="ambient", kind="background", detail=""))
                t += rng.uniform(20.0, 90.0)
            if action.goto and action.goto in self.flows.screens:
                idx = keys.index(action.goto)
            else:
                idx = (idx + 1) % len(keys)