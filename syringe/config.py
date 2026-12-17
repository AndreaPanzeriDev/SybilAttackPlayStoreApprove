"""Config schemas: syringe.yaml + accounts.yaml + devices.yaml."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

CONFIG_FILES = ("syringe.yaml", "accounts.yaml", "devices.yaml")


class ConfigError(ValueError):
    """Raised when a config file is missing or invalid."""


def parse_hhmm(value: object) -> int:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(value).strip())
    if not m:
        raise ConfigError(f"expected HH:MM, got {value!r}")
    hh, mm = int(m.group(1)), int(m.group(2))
    if not 0 <= hh <= 23 or not 0 <= mm <= 59:
        raise ConfigError(f"time out of range: {value!r}")
    return hh * 60 + mm


def fmt_hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _pair(raw: object, name: str, lo: int, hi: int) -> tuple[int, int]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise ConfigError(f"{name}: must be a [lo, hi] pair")
    lo_v, hi_v = int(raw[0]), int(raw[1])
    if not lo <= lo_v <= hi_v <= hi:
        raise ConfigError(f"{name}: {raw} outside [{lo}, {hi}] or inverted")
    return lo_v, hi_v


@dataclass(frozen=True)
class Profile:
    """When and how much a tester spawns."""

    key: str
    start: int  # minutes from midnight
    end: int
    sessions_min: int
    sessions_max: int
    session_min: int  # minutes
    session_max: int  # minutes
    timezone: str = "UTC"
    locale: str = "en-US"

    @staticmethod
    def from_yaml(key: str, raw: dict) -> "Profile":
        window = raw.get("window")
        if not isinstance(window, (list, tuple)) or len(window) != 2:
            raise ConfigError(f"profile {key!r}: window must be [HH:MM, HH:MM]")
        start, end = parse_hhmm(window[0]), parse_hhmm(window[1])
        if end <= start:
            raise ConfigError(f"profile {key!r}: window end must be after start")
        sessions = _pair(raw.get("sessions", [1, 2]), f"profile {key!r} sessions", 1, 10)
        minutes = _pair(raw.get("session_minutes", [8, 20]), f"profile {key!r} minutes", 2, 24 * 60)
        return Profile(
            key=key,
            start=start,
            end=end,
            sessions_min=sessions[0],
            sessions_max=sessions[1],
            session_min=minutes[0],
            session_max=minutes[1],
            timezone=str(raw.get("timezone", "UTC")),
            locale=str(raw.get("locale", "en-US")),
        )


@dataclass(frozen=True)
class Account:
    """A tester: Google account bound to one device, spawned by one profile."""

    id: str
    email: str
    device: str
    profile: str


@dataclass(frozen=True)
class Device:
    """An emulator (or later, a physical phone) a tester lives on."""

    id: str
    kind: str  # emulator | physical
    avd_name: str
    console_port: int  # console/adb port pair base (5554, 5556, ...)
    model: str
    android: int
    image: str = ""
    device_profile: str = "pixel_6"
    serialno: str = ""  # guest ro.serialno override (filled by serial_tag_for)

    @property
    def adb_port(self) -> int:
        return self.console_port + 1


@dataclass(frozen=True)
class SlotConfig:
    """Budgets for one serial rotation slot (boot -> session -> kill)."""

    boot_timeout_s: int = 240
    hard_cap_s: int = 1500
    teardown_s: int = 60


@dataclass(frozen=True)
class AvdDefaults:
    sdk_home: str = "~/android-sdk"
    image: str = "system-images;android-34;google_apis_playstore;x86_64"
    device_profile: str = "pixel_6"
    sdcard: str = "512M"
    ram_mb: int = 0  # 0 = emulator default


@dataclass(frozen=True)
class Config:
    package: str
    opt_in_url_template: str
    flows_file: str
    state_dir: str
    slot: SlotConfig
    avd: AvdDefaults
    profiles: dict[str, Profile]
    accounts: dict[str, Account]
    devices: dict[str, Device]
    session_budget_default_s: int = 600
    adb_path: str = "adb"

    @property
    def account_list(self) -> list[Account]:
        return list(self.accounts.values())

    @property
    def device_list(self) -> list[Device]:
        return list(self.devices.values())

    def opt_in_url(self, package: str | None = None) -> str:
        return self.opt_in_url_template.format(package=package or self.package)

    def device_for(self, account_id: str) -> Device:
        acct = self.accounts[account_id]
        return self.devices[acct.device]


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        raise ConfigError(f"missing config file: {path}")
    data = yaml.safe_load(path.read_text()) or {}
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: top level must be a mapping")
    return data


def load_config(config_dir: str | Path) -> Config:
    base = Path(config_dir).expanduser()
    main = _read_yaml(base / "syringe.yaml")
    accts_raw = _read_yaml(base / "accounts.yaml")
    devs_raw = _read_yaml(base / "devices.yaml")

    profiles: dict[str, Profile] = {}
    for key, raw in (accts_raw.get("profiles") or {}).items():
        profiles[str(key)] = Profile.from_yaml(str(key), raw)

    accounts: dict[str, Account] = {}
    for raw in accts_raw.get("accounts") or []:
        acct = Account(
            id=str(raw["id"]),
            email=str(raw.get("email", "")),
            device=str(raw["device"]),
            profile=str(raw.get("profile", "morning")),
        )
        if acct.id in accounts:
            raise ConfigError(f"accounts: duplicate id {acct.id!r}")
        accounts[acct.id] = acct

    devices: dict[str, Device] = {}
    for raw in devs_raw.get("devices") or []:
        dev = Device(
            id=str(raw["id"]),
            kind=str(raw.get("kind", "emulator")),
            avd_name=str(raw["avd_name"]),
            console_port=int(raw.get("console_port", 5554)),
            model=str(raw.get("model", "generic")),
            android=int(raw.get("android", 34)),
            image=str(raw.get("image", "")),
            device_profile=str(raw.get("device_profile", "pixel_6")),
            serialno=str(raw.get("serialno", "")),
        )
        if dev.id in devices:
            raise ConfigError(f"devices: duplicate id {dev.id!r}")
        devices[dev.id] = dev

    # Cross-validate.
    for acct in accounts.values():
        if acct.device not in devices:
            raise ConfigError(f"account {acct.id!r}: unknown device {acct.device!r}")
        if acct.profile not in profiles:
            raise ConfigError(f"account {acct.id!r}: unknown profile {acct.profile!r}")

    slot_raw = main.get("slot") or {}
    slot = SlotConfig(
        boot_timeout_s=int(slot_raw.get("boot_timeout_s", 240)),
        hard_cap_s=int(slot_raw.get("hard_cap_s", 1500)),
        teardown_s=int(slot_raw.get("teardown_s", 60)),
    )

    avd_raw = main.get("avd_defaults") or {}
    avd = AvdDefaults(
        sdk_home=str(avd_raw.get("sdk_home", "~/android-sdk")),
        image=str(avd_raw.get("image", "system-images;android-34;google_apis_playstore;x86_64")),
        device_profile=str(avd_raw.get("device_profile", "pixel_6")),
        sdcard=str(avd_raw.get("sdcard", "512M")),
        ram_mb=int(avd_raw.get("ram_mb", 0)),
    )

    cfg = Config(
        package=str(main.get("package", "com.example.app")),
        opt_in_url_template=str(
            main.get("opt_in_url_template", "https://play.google.com/apps/testing/{package}")
        ),
        flows_file=str(main.get("flows_file", "flows/app-flows.yaml")),
        state_dir=str(main.get("state_dir", "state")),
        slot=slot,
        avd=avd,
        profiles=profiles,
        accounts=accounts,
        devices=devices,
        session_budget_default_s=int((main.get("session_defaults") or {}).get("budget_s", 600)),
        adb_path=str(main.get("adb_path", "adb")),
    )
    return cfg


def resolve_device(cfg: Config, account_id: str) -> tuple[Account, Device]:
    """Account + its device, with AvdDefaults backfilled into the Device."""
    acct = cfg.accounts[account_id]
    dev = cfg.device_for(account_id)
    if not dev.serialno:
        from .emulator import serial_tag_for

        dev = Device(**{**dev.__dict__, "serialno": serial_tag_for(dev.id)})
    return acct, dev