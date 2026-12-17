"""Emulator lifecycle: AVD creation, headless boot, kill."""

from __future__ import annotations

import subprocess
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .adb import Adb, default_runner
from .config import AvdDefaults, Device

Runner = Callable[[list[str]], str]
Spawner = Callable[[list[str]], object]


class EmulatorError(RuntimeError):
    pass


def default_spawner(argv: list[str]) -> subprocess.Popen:
    return subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _sdk(avd: AvdDefaults, *rel: str) -> Path:
    return Path(avd.sdk_home).expanduser().joinpath(*rel)


def serial_tag_for(key: str) -> str:
    """Deterministic per-device guest serial.

    The emulator's default ``ro.serialno`` is a fixed token per emulator build
    (e.g. EMULATOR37X3X10X0), so twelve AVDs would cluster into one
    fingerprint. Override it per AVD with ``-prop ro.serialno=...``.
    """
    return f"SYR{zlib.crc32(key.encode()) & 0xFFFFFFFF:08X}"


@dataclass
class EmulatorCtl:
    avd: AvdDefaults
    runner: Runner = default_runner
    spawn: Spawner = default_spawner
    adb_factory: Callable[[str], Adb] = Adb

    @property
    def emulator_bin(self) -> Path:
        return _sdk(self.avd, "emulator", "emulator")

    @property
    def avdmanager_bin(self) -> Path:
        return _sdk(self.avd, "cmdline-tools", "latest", "bin", "avdmanager")

    @property
    def sdkmanager_bin(self) -> Path:
        return _sdk(self.avd, "cmdline-tools", "latest", "bin", "sdkmanager")

    def list_avds(self) -> list[str]:
        if not self.emulator_bin.exists():
            raise EmulatorError(f"emulator not found at {self.emulator_bin} (see docs/03)")
        out = self.runner([str(self.emulator_bin), "-list-avds"])
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def avd_exists(self, name: str) -> bool:
        try:
            return name in self.list_avds()
        except EmulatorError:
            return False

    def create_avd(self, name: str, image: str | None = None, device_profile: str | None = None,
                   sdcard: str | None = None, ram_mb: int = 0) -> None:
        argv = [
            str(self.avdmanager_bin), "create", "avd",
            "-n", name,
            "-k", image or self.avd.image,
            "-d", device_profile or self.avd.device_profile,
            "--sdcard", sdcard or self.avd.sdcard,
            "--force",
        ]
        self.runner(argv)
        if ram_mb:
            ini = Path("~/.android/avd").expanduser() / f"{name}.avd" / "avd.ini"
            text = ini.read_text() if ini.exists() else ""
            if "hw.ramSize" not in text:
                ini.parent.mkdir(parents=True, exist_ok=True)
                ini.write_text(text + f"hw.ramSize={ram_mb}\n")

    def install_image(self, image: str) -> None:
        """Install a system image, verifying the package id first.

        sdkmanager aborts *all* packages if one id is unresolvable, so check
        --list output before installing (lesson from the failed download).
        """
        listing = self.runner([str(self.sdkmanager_bin), "--list"])
        if image not in listing:
            raise EmulatorError(f"image {image!r} not in sdkmanager --list (typo? wrong channel?)")
        self.runner([str(self.sdkmanager_bin), image])

    def boot_args(self, dev: Device, port_base: int | None = None) -> list[str]:
        """Verified headless flag set (live smoke-tested on this host)."""
        port = port_base if port_base is not None else dev.console_port
        serial = dev.serialno or serial_tag_for(dev.id)
        return [
            str(self.emulator_bin),
            "-avd", dev.avd_name,
            "-no-window", "-no-audio", "-no-boot-anim", "-no-snapshot",
            "-gpu", "swiftshader_indirect",
            "-ports", f"{port},{port + 1}",
            "-prop", f"ro.serialno={serial}",
        ]

    def boot(self, dev: Device, port_base: int | None = None) -> subprocess.Popen:
        argv = self.boot_args(dev, port_base)
        return self.spawn(argv)

    def kill(self, serial: str) -> None:
        adb = self.adb_factory(serial)
        adb.kill()


def wait_boot(adb: Adb, timeout_s: int = 240) -> bool:
    """Boot wait with device-online grace: wait_for_device then poll prop."""
    adb.wait_for_device(timeout_s=60)
    return adb.boot_completed(timeout_s=timeout_s)