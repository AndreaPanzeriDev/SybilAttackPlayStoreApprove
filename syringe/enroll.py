"""Enrollment: open the Play opt-in page on-device and tap 'Become a tester'."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import date

from .adb import Adb, parse_bounds
from .config import Config

_BUTTON_PATTERNS = (
    re.compile(r"become a tester", re.IGNORECASE),
    re.compile(r"become a tester\b", re.IGNORECASE),
    re.compile(r"diventa (un )?tester", re.IGNORECASE),
    re.compile(r"tester\b", re.IGNORECASE),
)

_NODE_RE = re.compile(r"<node\b[^>]*/?>")


@dataclass
class EnrollResult:
    account_id: str
    package: str
    installed: bool
    tapped: tuple[int, int] | None
    detail: str


def find_tester_button(dump_xml: str) -> tuple[int, int] | None:
    """Center of the first 'Become a tester' node in a uiautomator dump."""
    for node in _NODE_RE.findall(dump_xml):
        text_m = re.search(r"text=\"([^\"]*)\"", node)
        if not text_m:
            continue
        for pat in _BUTTON_PATTERNS:
            if pat.search(text_m.group(1)):
                x1, y1, x2, y2 = parse_bounds(node)
                return ((x1 + x2) // 2, (y1 + y2) // 2)
    return None


def enroll(cfg: Config, adb: Adb, account_id: str, package: str | None = None,
           user: int | None = None, poll_s: int = 180, sleep=time.sleep,
           clock=time.monotonic) -> EnrollResult:
    """Open opt-in URL -> tap 'Become a tester' -> let Play install -> verify.

    Returns an EnrollResult; the caller records the opt-in date when
    ``installed`` is True. Falls back to a manual prompt (``tapped is None``).
    """
    pkg = package or cfg.package
    url = cfg.opt_in_url(pkg)
    adb.open_url(url, user=user)
    sleep(6.0)  # Play Store / browser loads the opt-in page
    dump = adb.uiautomator_dump()
    point = find_tester_button(dump)
    tapped = None
    detail = "page loaded"
    if point:
        adb.tap(point[0], point[1], user=user)
        tapped = point
        detail = f"tapped 'Become a tester' at {point}"
        sleep(4.0)
    else:
        detail = "no button found - confirm 'Become a tester' manually, then re-verify"

    # Poll pm path until Play finishes installing the app for this tester.
    deadline = clock() + poll_s
    while clock() < deadline:
        if adb.is_installed(pkg, user=user):
            return EnrollResult(account_id, pkg, True, tapped, detail + "; verified via pm path")
        sleep(5.0)
    return EnrollResult(account_id, pkg, False, tapped, detail + "; pm path timeout")