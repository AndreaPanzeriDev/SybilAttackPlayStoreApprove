"""Human-like gesture statistics: jitter, eased durations, mistaps."""

from __future__ import annotations

import math
import random


class Humanizer:
    def __init__(self, rng: random.Random, jitter_px: int = 8, mistap_rate: float = 0.05):
        self.rng = rng
        self.jitter_px = jitter_px
        self.mistap_rate = mistap_rate

    def tap(self, w: int, h: int, fx: float, fy: float) -> tuple[int, int]:
        """Fractional screen point -> pixel tap with jitter, clamped to screen."""
        j = self.jitter_px
        x = int(fx * w) + self.rng.randint(-j, j)
        y = int(fy * h) + self.rng.randint(-j, j)
        return (min(max(x, 2), w - 3), min(max(y, 2), h - 3))

    def mistap(self, x: int, y: int, w: int, h: int) -> tuple[int, int] | None:
        """~5% of taps land near-but-off target (then get corrected)."""
        if self.rng.random() >= self.mistap_rate:
            return None
        spread = max(w, h) // 12
        nx = min(max(x + self.rng.randint(-spread, spread), 2), w - 3)
        ny = min(max(y + self.rng.randint(-spread, spread), 2), h - 3)
        return (nx, ny)

    def dwell(self, lo_s: float = 0.4, hi_s: float = 3.5) -> float:
        """Log-normal inter-action pause, clipped to a sane band."""
        val = self.rng.lognormvariate(math.log(lo_s), 0.7)
        return min(max(val, lo_s * 0.5), hi_s)

    def read_dwell(self, lo_s: float = 1.5, hi_s: float = 9.0) -> float:
        """Longer pause after arriving at a screen (reading the content)."""
        val = self.rng.lognormvariate(math.log(lo_s * 1.6), 0.8)
        return min(max(val, lo_s), hi_s)

    def swipe_duration(self, distance_px: int, lo_ms: int = 180, hi_ms: int = 650) -> int:
        """Longer distance -> longer swipe, with human scatter (eased feel)."""
        base = lo_ms + (distance_px / 2000.0) * (hi_ms - lo_ms)
        jitter = self.rng.uniform(-0.12, 0.18) * base
        return int(min(max(base + jitter, lo_ms * 0.7), hi_ms * 1.3))