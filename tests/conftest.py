"""Shared fixtures: live config from the repo's example files, fake device layer."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from syringe.config import load_config
from syringe.fakes import FakeAdb, FakeClock, FakeSpawner
from syringe.flows import FlowGraph

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def config_dir(tmp_path: Path) -> Path:
    dst = tmp_path / "config"
    dst.mkdir()
    for name in ("syringe", "accounts", "devices"):
        shutil.copy(REPO / "config" / f"{name}.example.yaml", dst / f"{name}.yaml")
    return dst


@pytest.fixture()
def cfg(config_dir: Path):
    return load_config(config_dir)


@pytest.fixture()
def flows() -> FlowGraph:
    return FlowGraph.load(REPO / "flows" / "app-flows.yaml")


@pytest.fixture()
def clock():
    return FakeClock()


@pytest.fixture()
def spawner():
    return FakeSpawner()


@pytest.fixture()
def adb():
    return FakeAdb()