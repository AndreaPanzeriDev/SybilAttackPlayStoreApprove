"""Flow graphs: weighted random walks over screens with optional gotos."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


class FlowError(ValueError):
    pass


@dataclass(frozen=True)
class Action:
    kind: str            # tap | scroll_up | scroll_down | swipe | back | home | wait | text | open_app
    weight: int = 1
    fx: float = 0.5      # tap target (fraction of screen)
    fy: float = 0.5
    goto: str | None = None
    text: str = ""
    wait_s: float = 2.0


@dataclass(frozen=True)
class Screen:
    key: str
    actions: tuple[Action, ...]


@dataclass
class FlowGraph:
    start: str
    screens: dict[str, Screen]
    ambient_background_prob: float = 0.15
    ambient_playstore_prob: float = 0.10
    ambient_home_prob: float = 0.10

    @staticmethod
    def from_yaml(raw: dict) -> "FlowGraph":
        screens_raw = raw.get("screens") or {}
        if not screens_raw:
            raise FlowError("flows: no screens defined")
        screens: dict[str, Screen] = {}
        for key, sraw in screens_raw.items():
            acts = []
            for a in sraw.get("actions") or []:
                acts.append(Action(
                    kind=str(a.get("kind", "tap")),
                    weight=int(a.get("weight", 1)),
                    fx=float(a.get("fx", 0.5)),
                    fy=float(a.get("fy", 0.5)),
                    goto=a.get("goto"),
                    text=str(a.get("text", "")),
                    wait_s=float(a.get("wait_s", 2.0)),
                ))
            if not acts:
                raise FlowError(f"screen {key!r}: no actions")
            screens[str(key)] = Screen(key=str(key), actions=tuple(acts))
        start = str(raw.get("start", next(iter(screens))))
        if start not in screens:
            raise FlowError(f"flows: start screen {start!r} not in screens")
        amb = raw.get("ambient") or {}
        return FlowGraph(
            start=start,
            screens=screens,
            ambient_background_prob=float(amb.get("background", 0.15)),
            ambient_playstore_prob=float(amb.get("playstore", 0.10)),
            ambient_home_prob=float(amb.get("home", 0.10)),
        )

    @staticmethod
    def load(path: str | Path) -> "FlowGraph":
        p = Path(path)
        if not p.exists():
            raise FlowError(f"flows file not found: {p}")
        return FlowGraph.from_yaml(yaml.safe_load(p.read_text()) or {})

    def pick(self, screen_key: str, rng) -> Action:
        screen = self.screens[screen_key]
        total = sum(a.weight for a in screen.actions)
        r = rng.random() * total
        acc = 0.0
        for a in screen.actions:
            acc += a.weight
            if r <= acc:
                return a
        return screen.actions[-1]

    def walk(self, rng, n_steps: int, on_action=lambda a, s: None) -> list[tuple[str, Action]]:
        """Weighted random walk; gotos jump screens, others advance linearly."""
        keys = list(self.screens)
        idx = keys.index(self.start)
        trail: list[tuple[str, Action]] = []
        for _ in range(n_steps):
            cur = keys[idx]
            action = self.pick(cur, rng)
            on_action(action, cur)
            trail.append((cur, action))
            if action.goto and action.goto in self.screens:
                idx = keys.index(action.goto)
            else:
                idx = (idx + 1) % len(keys)
        return trail