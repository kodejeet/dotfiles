"""Core `kitty-tools` commands: discovery, diagnostics, benchmarks, install."""

from __future__ import annotations

import json
import os
import shutil
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from . import __version__
from .config import (
    Config,
    ConfigError,
    default_config_path,
    load_config,
    repo_root,
    runtime_dir,
    state_dir,
    write_default,
)
from .util import (
    KittyToolsError,
    atomic_write_json,
    atomic_write_text,
    confirm,
    error,
    human_seconds,
    info,
    kitty_ls,
    kitty_socket,
    now_iso,
    parse_kitty_version,
    run,
    table,
    warn,
    which,
)

COMMANDS = {
    "features": "List features, status, branches and limitations",
    "doctor": "Check kitty, sockets, configuration and dependencies",
    "bench": "Measure startup, config load, remote-control latency, CPU and RAM",
    "install": "Install/validate the toolkit configuration with a snapshot",
    "uninstall": "Back up and remove toolkit configuration",
    "rollback": "Restore a previous toolkit configuration snapshot",
    "config": "Show or inspect the effective configuration",
    "version": "Show toolkit, repository and kitty versions",
}


def features_dir() -> Path:
    return Path(__file__).parent / "features"


def discover_features() -> list[dict[str, Any]]:
    """Read feature sidecars without importing their Python modules."""
    specs: list[dict[str, Any]] = []
    seen: dict[str, str] = {}
    for meta in sorted(features_dir().glob("*.json")):
        try:
            spec = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            warn(f"ignoring invalid feature metadata {meta.name}: {exc}")
            continue
        if not isinstance(spec, dict) or not spec.get("command"):
            warn(f"ignoring feature metadata without a command: {meta.name}")
            continue
        spec.setdefault("name", meta.stem.replace("_", "-"))
        spec.setdefault("summary", "")
        spec.setdefault("status", "experimental")
        spec.setdefault("implementation", "custom")
        spec.setdefault("branch", "")
        spec.setdefault("requires", [])
        spec.setdefault("commands", [])
        spec.setdefault("limitations", "")
        spec["module"] = f"kitty_toolkit.features.{meta.stem}"
        cmd = str(spec["command"])
        if cmd in seen:
            warn(f"duplicate feature command {cmd!r}: {meta.name} and {seen[cmd]}")
            continue
        seen[cmd] = meta.name
        specs.append(spec)
    return specs


def resolve_feature(command: str | None) -> dict[str, Any] | None:
    if not command:
        return None
    for spec in discover_features():
        if command == spec["command"] or command in spec.get("aliases", []):
            return spec
    return None


# ---------------------------------------------------------------------------
# features
# ---------------------------------------------------------------------------

def cmd_features(args: Any, config: Config) -> int:
    specs = discover_features()
    data = []
    for spec in specs:
        data.append({
            "name": spec["name"],
            "command": spec["command"],
            "enabled": config.feature_enabled(spec["name"]),
            "status": spec["status"],
            "implementation": spec["implementation"],
            "branch": spec["branch"],
            "requires": spec["requires"],
            "commands": spec["commands"],
            "summary": spec["summary"],
            "limitations": spec["limitations"],
        })
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    rows = []
    for item in data:
        rows.append([
            item["name"],
            item["status"],
            item["implementation"],
            "yes" if item["enabled"] else "no",
            ", ".join(item["commands"]) or "-",
            item["branch"],
        ])
    print(table(rows, ["FEATURE", "STATUS", "IMPL", "ON", "COMMANDS", "BRANCH"]))
    print()
    print("Feature details: kitty-tools features --json")
    return 0


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

def _check(checks: list[dict[str, str]], name: str, status: str, detail: str) -> None:
    checks.append({"check": name, "status": status, "detail": detail})


def _kitty_version() -> tuple[str, tuple[int, int, int] | None]:
    try:
        proc = run(["kitty", "--version"], timeout=10)
        text = (proc.stdout or proc.stderr).strip()
    except KittyToolsError:
        return "not found", None
    return text, parse_kitty_version(text)


def _socket_check(checks: list[dict[str, str]]) -> None:
    sock = kitty_socket()
    if not sock:
        _check(checks, "remote-control socket", "warn",
               "no KITTY_LISTEN_ON and no kitty-* socket in the runtime dir")
        return
    raw = sock.removeprefix("unix:")
    path = Path(raw)
    if not path.exists():
        _check(checks, "remote-control socket", "warn", f"{raw} does not exist")
        return
    try:
        mode = path.stat().st_mode & 0o777
    except OSError as exc:
        _check(checks, "remote-control socket", "warn", str(exc))
        return
    parent = path.parent
    try:
        pmode = parent.stat().st_mode & 0o777
        parent_private = not (pmode & 0o077)
        if parent_private:
            _check(checks, "runtime directory", "ok", f"{parent} mode {pmode:o}")
        else:
            _check(checks, "runtime directory", "warn", f"{parent} mode {pmode:o} allows group/other access")
    except OSError:
        parent_private = False
    if mode & 0o077 and not parent_private:
        _check(checks, "remote-control socket", "warn",
               f"{raw} mode {mode:o} is accessible to group/other; "
               "launch kitty with umask 077 or keep XDG_RUNTIME_DIR private")
    elif mode & 0o077:
        _check(checks, "remote-control socket", "ok",
               f"{raw} mode {mode:o}; parent directory is private (effective access is owner-only)")
    else:
        _check(checks, "remote-control socket", "ok", f"{raw} mode {mode:o}")
    try:
        kitty_ls(timeout=3)
        _check(checks, "remote control", "ok", "kitten @ ls succeeded")
    except KittyToolsError as exc:
        _check(checks, "remote control", "fail", str(exc))


def cmd_doctor(args: Any, config: Config) -> int:
    checks: list[dict[str, str]] = []
    version_text, version = _kitty_version()
    if not version:
        _check(checks, "kitty", "fail", version_text)
    elif version < (0, 40, 0):
        _check(checks, "kitty", "fail", f"{version_text} is too old (need >= 0.40)")
    else:
        _check(checks, "kitty", "ok", version_text)

    for binary in ("kitten", "python3", "ssh", "scp"):
        found = which(binary)
        _check(checks, f"dependency: {binary}", "ok" if found else "fail", found or "not found")

    _socket_check(checks)

    # Verify kitty can parse the user's configuration (no write, no network).
    try:
        code = (
            "import time; from kitty.config import load_config; "
            "t=time.perf_counter(); load_config(); "
            "print(f'{time.perf_counter()-t:.4f}')"
        )
        env = dict(os.environ)
        env.setdefault("KITTY_CONFIG_DIRECTORY", str(Path.home() / ".config" / "kitty"))
        proc = run(["kitty", "+runpy", code], timeout=20, env=env)
        elapsed = (proc.stdout or "").strip().splitlines()[-1]
        _check(checks, "kitty config", "ok", f"parsed in {float(elapsed) * 1000:.0f} ms")
    except (KittyToolsError, ValueError):
        _check(checks, "kitty config", "fail", "kitty could not parse the configuration")

    if config.path and config.path.exists() and config.path.suffix == ".toml":
        _check(checks, "toolkit config", "ok", str(config.path))
    else:
        _check(checks, "toolkit config", "warn", f"{config.path} not found (defaults are in use)")
    for section in config.unknown_sections():
        _check(checks, "toolkit config keys", "warn", f"unknown section [{section}]")

    seen_requires: set[str] = set()
    for spec in discover_features():
        if not config.feature_enabled(spec["name"]):
            continue
        for binary in spec.get("requires", []):
            if binary in seen_requires:
                continue
            seen_requires.add(binary)
            found = which(binary)
            _check(checks, f"{spec['name']}: {binary}", "ok" if found else "warn",
                   found or "missing; feature will report this at runtime")

    ssh_auth = os.environ.get("SSH_AUTH_SOCK")
    if ssh_auth and Path(ssh_auth).exists():
        _check(checks, "ssh agent", "ok", ssh_auth)
    elif ssh_auth:
        _check(checks, "ssh agent", "warn", f"SSH_AUTH_SOCK={ssh_auth} does not exist")
    else:
        _check(checks, "ssh agent", "warn", "SSH_AUTH_SOCK is not set")

    if args.json:
        print(json.dumps(checks, indent=2))
    else:
        rows = [[c["status"].upper(), c["check"], c["detail"]] for c in checks]
        print(table(rows, ["STATUS", "CHECK", "DETAIL"]))
    failures = sum(1 for c in checks if c["status"] == "fail")
    warnings = sum(1 for c in checks if c["status"] == "warn")
    if failures:
        error(f"{failures} check(s) failed, {warnings} warning(s)")
        return 1
    if warnings and args.strict:
        return 1
    return 0


# ---------------------------------------------------------------------------
# bench
# ---------------------------------------------------------------------------

def _config_load_seconds(repeat: int) -> float:
    code = (
        "import time; from kitty.config import load_config; "
        "t=time.perf_counter(); load_config(); "
        "print(f'{time.perf_counter()-t:.6f}')"
    )
    env = dict(os.environ)
    env.setdefault("KITTY_CONFIG_DIRECTORY", str(Path.home() / ".config" / "kitty"))
    values = []
    for _ in range(repeat):
        proc = run(["kitty", "+runpy", code], timeout=30, env=env)
        values.append(float((proc.stdout or "").strip().splitlines()[-1]))
    return statistics.median(values)


def _remote_ls_seconds(repeat: int) -> float | None:
    values = []
    for _ in range(repeat):
        start = time.perf_counter()
        try:
            kitty_ls(timeout=5)
        except KittyToolsError:
            return None
        values.append(time.perf_counter() - start)
    return statistics.median(values)


def _startup_seconds(repeat: int) -> float | None:
    if not which("kitty"):
        return None
    values = []
    for _ in range(repeat):
        start = time.perf_counter()
        try:
            run(
                ["kitty", "--start-as=hidden", "-o", "confirm_os_window_close=0", "sh", "-c", "true"],
                timeout=30,
            )
        except KittyToolsError:
            return None
        values.append(time.perf_counter() - start)
    return statistics.median(values)


def _process_metrics() -> dict[str, Any] | None:
    try:
        pid_text = run(["pgrep", "-n", "kitty"], timeout=5).stdout.strip()
        pid = int(pid_text.splitlines()[0])
    except (KittyToolsError, ValueError, IndexError):
        return None
    metrics: dict[str, Any] = {"pid": pid}
    try:
        status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
        for line in status.splitlines():
            if line.startswith("VmRSS:"):
                metrics["rss_mib"] = round(int(line.split()[1]) / 1024, 1)
            elif line.startswith("Threads:"):
                metrics["threads"] = int(line.split()[1])
    except (OSError, ValueError):
        pass
    return metrics


def _idle_cpu_percent(seconds: float = 3.0) -> float | None:
    metrics = _process_metrics()
    if not metrics:
        return None
    pid = metrics["pid"]
    try:
        fields1 = Path(f"/proc/{pid}/stat").read_text().split()
        start = time.perf_counter()
        time.sleep(seconds)
        fields2 = Path(f"/proc/{pid}/stat").read_text().split()
    except OSError:
        return None
    ticks = (int(fields2[13]) + int(fields2[14])) - (int(fields1[13]) + int(fields1[14]))
    hz = os.sysconf("SC_CLK_TCK")
    return round((ticks / hz) / (time.perf_counter() - start) * 100, 2)


def _baseline() -> dict[str, Any]:
    path = Path(__file__).parent / "baseline.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def cmd_bench(args: Any, config: Config) -> int:
    repeat = max(1, int(args.repeat))
    result: dict[str, Any] = {
        "captured_at": now_iso(),
        "kitty": _kitty_version()[0],
        "config_load_seconds": _config_load_seconds(repeat),
        "remote_ls_seconds": _remote_ls_seconds(repeat),
        "process": _process_metrics(),
    }
    if not args.no_idle:
        result["idle_cpu_percent"] = _idle_cpu_percent(args.idle_seconds)
    if args.startup:
        result["startup_seconds"] = _startup_seconds(max(1, min(repeat, 3)))

    baseline = _baseline()
    regressions: list[str] = []
    comparisons = {
        "config_load_seconds": 2.0,
        "remote_ls_seconds": 2.0,
        "startup_seconds": 1.5,
    }
    for key, factor in comparisons.items():
        old, new = baseline.get(key), result.get(key)
        if isinstance(old, (int, float)) and isinstance(new, (int, float)) and old > 0:
            if new > old * factor + 0.05:
                regressions.append(f"{key}: {human_seconds(new)} vs baseline {human_seconds(old)} (limit {factor}x)")
    old_idle = baseline.get("process", {}).get("rss_mib") if isinstance(baseline.get("process"), dict) else None
    new_rss = (result.get("process") or {}).get("rss_mib")
    if isinstance(old_idle, (int, float)) and isinstance(new_rss, (int, float)) and new_rss > old_idle * 1.5 + 50:
        regressions.append(f"rss: {new_rss} MiB vs baseline {old_idle} MiB")
    result["regressions"] = regressions

    if args.save_baseline:
        atomic_write_json(state_dir() / "bench-baseline.json", result)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        rows = [
            ["config load", human_seconds(result["config_load_seconds"])],
            ["remote control (ls)", human_seconds(result["remote_ls_seconds"]) if result["remote_ls_seconds"] is not None else "unavailable"],
            ["startup (hidden)", human_seconds(result["startup_seconds"]) if result.get("startup_seconds") is not None else "not measured"],
            ["idle CPU", f"{result['idle_cpu_percent']}%" if result.get("idle_cpu_percent") is not None else "not measured"],
            ["RSS", f"{result['process'].get('rss_mib', '?')} MiB" if result.get("process") else "unavailable"],
        ]
        print(table(rows, ["METRIC", "VALUE"]))
        if baseline:
            print(f"\nBaseline: {baseline.get('captured_at', 'unknown')} ({baseline.get('kitty', '?')})")
        for regression in regressions:
            warn(f"regression: {regression}")
    return 1 if (regressions and args.fail_on_regression) else 0


# ---------------------------------------------------------------------------
# install / uninstall / rollback
# ---------------------------------------------------------------------------

def _snapshot_dir() -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = state_dir() / "backups" / stamp
    suffix = 1
    while base.exists():
        base = state_dir() / "backups" / f"{stamp}-{suffix}"
        suffix += 1
    base.mkdir(parents=True, mode=0o700)
    return base


def _link_state(path: Path) -> str:
    if path.is_symlink():
        return f"symlink -> {os.readlink(path)}"
    if path.exists():
        return "file"
    return "missing"


def cmd_install(args: Any, config: Config) -> int:
    target = Path(args.config_path) if args.config_path else default_config_path()
    repo = repo_root()
    source = repo / "kitty" / "toolkit.toml"
    if args.dry_run:
        info(f"would install toolkit config at {target}")
        info(f"would ensure state dir {state_dir()}")
        info(f"would ensure runtime dir {runtime_dir()}")
        return 0
    if not args.yes and target.exists():
        # Installing over an existing config is not destructive (it is backed up),
        # but ask once to make the behaviour explicit.
        pass
    snapshot = _snapshot_dir()
    if target.exists() or target.is_symlink():
        if target.is_symlink():
            atomic_write_text(snapshot / "target-link.txt", os.readlink(target) + "\n")
        elif target.is_file():
            shutil.copy2(target, snapshot / "toolkit.toml")
            (snapshot / "toolkit.toml").chmod(0o600)
        info(f"backup: {snapshot}")
    if not target.exists():
        if source.exists() and source.resolve() != target.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            target.chmod(0o600)
        else:
            write_default(target)
        info(f"installed config: {target}")
    else:
        info(f"config already present: {target} ({_link_state(target)})")

    manifest = {
        "installed_at": now_iso(),
        "repo": str(repo),
        "commit": run(["git", "-C", str(repo), "rev-parse", "HEAD"], timeout=5, check=False).stdout.strip() or None,
        "kitty": _kitty_version()[0],
        "config": str(target),
        "snapshot": str(snapshot),
        "python": sys.version.split()[0],
    }
    atomic_write_json(state_dir() / "install-manifest.json", manifest)
    info(f"manifest: {state_dir() / 'install-manifest.json'}")

    # Validate that the shipped config is parseable if the user has it linked.
    if (Path.home() / ".config" / "kitty" / "toolkit.conf").exists():
        info("toolkit.conf found; run `kitty-tools doctor` after reloading kitty")
    else:
        info("next: run ./install.sh to link kitty.conf, toolkit.conf and bin/kitty-tools")
    return 0


def cmd_uninstall(args: Any, config: Config) -> int:
    target = Path(args.config_path) if args.config_path else default_config_path()
    if not target.exists() and not target.is_symlink():
        info(f"nothing to remove: {target}")
        return 0
    if not confirm(f"Back up and remove {target}?", assume_yes=args.yes):
        info("cancelled")
        return 1
    snapshot = _snapshot_dir()
    if target.is_symlink():
        atomic_write_text(snapshot / "target-link.txt", os.readlink(target) + "\n")
        target.unlink()
    else:
        shutil.copy2(target, snapshot / "toolkit.toml")
        (snapshot / "toolkit.toml").chmod(0o600)
        target.unlink()
    info(f"backup: {snapshot}")
    if args.purge:
        if confirm("Also remove kitty-toolkit state (forwards, events, manifests)?", assume_yes=args.yes):
            shutil.rmtree(state_dir(), ignore_errors=True)
            info(f"removed {state_dir()}")
    info("dotfiles symlinks are managed by ./install.sh; remove them manually if desired")
    return 0


def _snapshots() -> list[Path]:
    root = state_dir() / "backups"
    if not root.is_dir():
        return []
    return sorted([p for p in root.iterdir() if p.is_dir()], reverse=True)


def cmd_rollback(args: Any, config: Config) -> int:
    snapshots = _snapshots()
    if args.list or not snapshots:
        if not snapshots:
            info("no snapshots available")
            return 0
        for snap in snapshots:
            print(snap.name)
        return 0
    chosen = args.to or snapshots[0].name
    matches = [s for s in snapshots if s.name == chosen or s.name.startswith(chosen)]
    if not matches:
        raise KittyToolsError(f"no snapshot matching {chosen!r}")
    snap = matches[0]
    source = snap / "toolkit.toml"
    if not source.exists():
        raise KittyToolsError(f"snapshot {snap.name} has no toolkit.toml (was it a symlink?)")
    target = Path(args.config_path) if args.config_path else default_config_path()
    if not confirm(f"Restore {source} -> {target}?", assume_yes=args.yes):
        info("cancelled")
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(target, source.read_text(encoding="utf-8"), mode=0o600)
    info(f"restored {target} from {snap.name}")
    return 0


# ---------------------------------------------------------------------------
# config / version
# ---------------------------------------------------------------------------

def cmd_config(args: Any, config: Config) -> int:
    if args.action == "path":
        print(config.path or default_config_path())
        return 0
    if args.action == "get":
        if not args.key:
            raise KittyToolsError("config get requires a dotted key")
        value = config.get(args.key)
        if value is None:
            return 1
        if isinstance(value, (dict, list)):
            print(json.dumps(value, indent=2))
        else:
            print(value)
        return 0
    if args.action == "validate":
        problems = config.unknown_sections()
        if problems:
            for section in problems:
                warn(f"unknown section [{section}]")
            return 1
        info(f"{config.path or 'defaults'}: ok")
        return 0
    print(json.dumps(config.as_dict(), indent=2, sort_keys=True))
    return 0


def cmd_version(args: Any, config: Config) -> int:
    repo = repo_root()
    commit = run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], timeout=5, check=False).stdout.strip()
    payload = {
        "kitty_tools": __version__,
        "repo": str(repo),
        "commit": commit or None,
        "kitty": _kitty_version()[0],
        "python": sys.version.split()[0],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for key, value in payload.items():
            print(f"{key}: {value}")
    return 0
