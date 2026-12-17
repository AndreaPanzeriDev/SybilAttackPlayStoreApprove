"""Typer CLI: init / avds / devices / schedule / session / slot / run / enroll / report / simulate."""

from __future__ import annotations

import shutil
from datetime import date, datetime
from pathlib import Path

import typer

from . import __version__
from .adb import Adb, default_runner, make_runner
from .config import CONFIG_FILES, Config, load_config
from .emulator import EmulatorCtl
from .flows import FlowGraph

app = typer.Typer(help="Syringe — serial-rotating Play-tester emulator farm.")
avds_app = typer.Typer(help="AVD lifecycle.", no_args_is_help=True)
devices_app = typer.Typer(help="Device fleet status.", no_args_is_help=True)
app.add_typer(avds_app, name="avds")
app.add_typer(devices_app, name="devices")


def _cfg(config_dir: Path) -> Config:
    cfg = load_config(config_dir)
    return cfg


def _flows(cfg: Config, config_dir: Path) -> FlowGraph:
    p = Path(cfg.flows_file)
    if not p.is_absolute():
        p = config_dir.parent / p
    return FlowGraph.load(p)


def _db(cfg: Config, config_dir: Path, db: Path | None) -> Path:
    if db:
        return db
    return Path(cfg.state_dir).expanduser() / "syringe.db"


def _adb(cfg: Config, serial: str | None = None) -> Adb:
    return Adb(serial, runner=make_runner(cfg.adb_path))


def _adb_factory(cfg: Config):
    return lambda serial: _adb(cfg, serial)


def _ctl(cfg: Config, config_dir: Path) -> EmulatorCtl:
    return EmulatorCtl(avd=cfg.avd, runner=default_runner, adb_factory=_adb_factory(cfg))


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context,
         version: bool = typer.Option(False, "--version", help="Print version.")):
    if version:
        typer.echo(f"syringe {__version__}")
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit()


@app.command()
def init(config_dir: Path = typer.Option(Path("config"), "--config-dir"),
         force: bool = typer.Option(False, "--force")):
    """Copy *.example.yaml templates to live config files."""
    created = []
    for name in CONFIG_FILES:
        live = config_dir / name
        example = config_dir / name.replace(".yaml", ".example.yaml")
        if live.exists() and not force:
            continue
        if not example.exists():
            typer.secho(f"  missing template: {example}", fg=typer.colors.YELLOW)
            continue
        shutil.copy(example, live)
        created.append(str(live))
    typer.secho(f"created {len(created)} config file(s)", fg=typer.colors.GREEN)
    for c in created:
        typer.echo(f"  {c}")


@devices_app.command("ping")
def devices_ping(config_dir: Path = typer.Option(Path("config"), "--config-dir")):
    """Live `adb devices` + configured fleet cross-check."""
    cfg = _cfg(config_dir)
    out = _adb(cfg).raw("devices")
    live = {}
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            live[parts[0]] = parts[1]
    typer.echo(f"adb devices: {len(live)} online")
    for dev in cfg.device_list:
        state = live.get(f"emulator-{dev.console_port}", "absent")
        typer.echo(f"  {dev.id:<12} avd={dev.avd_name:<12} port={dev.console_port} "
                   f"model={dev.model:<10} api={dev.android}  [{state}]")


@avds_app.command("list")
def avds_list(config_dir: Path = typer.Option(Path("config"), "--config-dir")):
    cfg = _cfg(config_dir)
    ctl = _ctl(cfg, config_dir)
    for name in ctl.list_avds():
        typer.echo(name)


@avds_app.command("create")
def avds_create(name: str = typer.Argument(...),
                config_dir: Path = typer.Option(Path("config"), "--config-dir"),
                image: str = typer.Option("", "--image"),
                profile: str = typer.Option("", "--device-profile")):
    cfg = _cfg(config_dir)
    ctl = _ctl(cfg, config_dir)
    typer.echo(f"creating {name} ({image or cfg.avd.image})...")
    ctl.create_avd(name, image=image or None, device_profile=profile or None)
    typer.secho(f"  created {name}", fg=typer.colors.GREEN)


@app.command()
def schedule(day: str = typer.Option("", "--day", help="YYYY-MM-DD (default today)"),
             config_dir: Path = typer.Option(Path("config"), "--config-dir")):
    """Print the staggered wake map for a day."""
    from .scheduler import preview_lines

    cfg = _cfg(config_dir)
    d = date.fromisoformat(day) if day else date.today()
    for line in preview_lines(cfg, d):
        typer.echo(line)


@app.command()
def session(account_id: str = typer.Argument(...),
            config_dir: Path = typer.Option(Path("config"), "--config-dir"),
            package: str = typer.Option("", "--package"),
            budget: int = typer.Option(0, "--budget", help="seconds (0 = profile default)"),
            seed: int = typer.Option(-1, "--seed"),
            dry: bool = typer.Option(False, "--dry")):
    """Run one in-app session for an account (needs a booted device unless --dry)."""
    from .session import SessionEngine

    cfg = _cfg(config_dir)
    acct = cfg.accounts[account_id]
    dev = cfg.device_for(account_id)
    prof = cfg.profiles[acct.profile]
    budget_s = budget or min(prof.session_max, cfg.session_budget_default_s // 60) * 60
    seed_val = seed if seed >= 0 else int(datetime.now().timestamp()) % 100000
    if dry:
        engine = SessionEngine(adb=None, flows=_flows(cfg, config_dir),
                               package=package or cfg.package,
                               state_dir=cfg.state_dir)
    else:
        engine = SessionEngine(adb=_adb(cfg, f"emulator-{dev.console_port}"),
                               flows=_flows(cfg, config_dir),
                               package=package or cfg.package,
                               state_dir=cfg.state_dir)
    res = engine.run(acct, budget_s=budget_s, rng_seed=seed_val, dry=dry)
    typer.echo(f"session {acct.id} seed={seed_val} dur={res.duration_s}s "
               f"actions={res.actions} error={res.error or '-'}")
    for s in res.steps:
        typer.echo(f"  {s.t:>7.1f}s [{s.screen}] {s.kind} {s.detail}")


@app.command()
def slot(account_id: str = typer.Argument(...),
         config_dir: Path = typer.Option(Path("config"), "--config-dir"),
         package: str = typer.Option("", "--package"),
         budget: int = typer.Option(0, "--budget")):
    """One full rotation slot: boot AVD -> session -> record -> kill."""
    from .session import SessionEngine
    from .tracker import Tracker
    from .worker import RotationWorker

    cfg = _cfg(config_dir)
    db = Tracker(_db(cfg, config_dir, None))
    ctl = _ctl(cfg, config_dir)
    acct = cfg.accounts[account_id]
    dev = cfg.device_for(account_id)
    prof = cfg.profiles[acct.profile]
    budget_s = budget or prof.session_max * 60
    from .scheduler import Wake
    wake = Wake(account_id=account_id, day=date.today(), minute=0,
                session_budget_s=budget_s, session_count=1)
    worker = RotationWorker(cfg=cfg, tracker=db, ctl=ctl, flows=_flows(cfg, config_dir),
                            adb_factory=_adb_factory(cfg), package=package or cfg.package)
    typer.echo(f"slot {acct.id} on {dev.avd_name} (port {dev.console_port})...")
    out = worker.run_slot(wake)
    typer.echo(f"  booted={out.booted} boot_s={out.boot_s} killed={out.killed} "
               f"error={out.error or '-'}")
    if out.result:
        typer.echo(f"  session dur={out.result.duration_s}s actions={out.result.actions}")


@app.command()
def run(day: str = typer.Option("", "--day"),
         config_dir: Path = typer.Option(Path("config"), "--config-dir"),
         package: str = typer.Option("", "--package"),
         loop: bool = typer.Option(False, "--loop", help="daemon: repeat every day")):
    """Run the day's rotation (or loop as a daemon)."""
    from .tracker import Tracker
    from .worker import RotationWorker

    cfg = _cfg(config_dir)
    db = Tracker(_db(cfg, config_dir, None))
    ctl = _ctl(cfg, config_dir)
    worker = RotationWorker(cfg=cfg, tracker=db, ctl=ctl, flows=_flows(cfg, config_dir),
                            adb_factory=_adb_factory(cfg), package=package or cfg.package)
    while True:
        d = date.fromisoformat(day) if day else date.today()
        outcomes = worker.run_day(d)
        typer.echo(f"[{datetime.now().isoformat(timespec='seconds')}] day {d}: "
                   f"{len(outcomes)} slots, "
                   f"{sum(1 for o in outcomes if o.ok)} ok")
        if not loop or day:
            break
        # Daemon cadence: the tracker's per-day session counts make re-runs
        # idempotent, so a 5-minute tick is safe.
        import time as _time

        _time.sleep(300)


@app.command()
def enroll(account_id: str = typer.Argument(...),
           config_dir: Path = typer.Option(Path("config"), "--config-dir"),
           package: str = typer.Option("", "--package"),
           user: int = typer.Option(None, "--user"),
           poll: int = typer.Option(180, "--poll"),
           record_day: str = typer.Option("", "--record-day", help="ISO date to record")):
    """Open the Play opt-in page on the tester's device and tap through."""
    from .enroll import enroll as do_enroll
    from .tracker import Tracker

    cfg = _cfg(config_dir)
    dev = cfg.device_for(account_id)
    adb = _adb(cfg, f"emulator-{dev.console_port}")
    typer.echo(f"enrolling {account_id} on {dev.avd_name} -> {cfg.opt_in_url(package or cfg.package)}")
    res = do_enroll(cfg, adb, account_id, package=package or None, user=user, poll_s=poll)
    typer.echo(f"  installed={res.installed} tapped={res.tapped} :: {res.detail}")
    if res.installed:
        db = Tracker(_db(cfg, config_dir, None))
        opt_day = date.fromisoformat(record_day) if record_day else date.today()
        db.record_opt_in(account_id, opt_day)
        typer.secho(f"  opt-in recorded for {opt_day.isoformat()}", fg=typer.colors.GREEN)


@app.command()
def opt_in(account_id: str = typer.Argument(...),
           config_dir: Path = typer.Option(Path("config"), "--config-dir"),
           day: str = typer.Option("", "--day")):
    """Record an opt-in date manually (adb fallback path)."""
    from .tracker import Tracker

    cfg = _cfg(config_dir)
    db = Tracker(_db(cfg, config_dir, None))
    d = date.fromisoformat(day) if day else date.today()
    db.record_opt_in(account_id, d)
    typer.secho(f"opt-in {account_id} = {d.isoformat()}", fg=typer.colors.GREEN)


@app.command()
def report(config_dir: Path = typer.Option(Path("config"), "--config-dir"),
           day: str = typer.Option("", "--day"),
           db: Path = typer.Option(None, "--db"),
           out: Path = typer.Option(None, "--out")):
    """Render the markdown health report."""
    from .report import render_report
    from .tracker import Tracker

    cfg = _cfg(config_dir)
    tracker = Tracker(db or _db(cfg, config_dir, None))
    today = date.fromisoformat(day) if day else date.today()
    md = render_report(cfg, tracker, today)
    if out:
        out.write_text(md)
        typer.echo(f"wrote {out}")
    else:
        typer.echo(md)


@app.command()
def simulate(days: int = typer.Option(15, "--days"),
             seed: int = typer.Option(42, "--seed"),
             config_dir: Path = typer.Option(Path("config"), "--config-dir"),
             out: Path = typer.Option(Path("state/sim"), "--out")):
    """Dry-run N days of rotation on the fake device layer."""
    from .simulate import simulate as run_sim

    cfg = _cfg(config_dir)
    result = run_sim(cfg, _flows(cfg, config_dir), days=days, seed=seed, out_dir=out)
    typer.echo(result["report_md"])
    typer.echo(f"\nartifacts: {result['sessions_jsonl']}  {result['report']}")


if __name__ == "__main__":
    app()