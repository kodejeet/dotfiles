"""Session save/restore using kitty's native session actions.

Native `save_as_session` restores windows, tabs, layouts and working
directories.  It does **not** preserve arbitrary running processes.  For process
persistence we detect tmux sessions and can reattach them explicitly.

New saves default to the XDG state directory so daily use does not dirty the
dotfiles repo.  Existing/tracked sessions in `~/.config/kitty/sessions` remain
readable; use `--tracked` to save there deliberately.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from ..config import Config, state_dir
from ..util import (
    KittyToolsError,
    atomic_write_json,
    atomic_write_text,
    confirm,
    info,
    kitty_ls,
    kitty_remote,
    iter_windows,
    read_json,
    run as run_cmd,
    state_path,
    warn,
    which,
)

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_name(name: str) -> str:
    name = (name or "").strip()
    if not NAME_RE.match(name):
        raise KittyToolsError("session name must match [A-Za-z0-9][A-Za-z0-9._-]* (max 64 chars)")
    return name


def configured_dirs(config: Config) -> list[Path]:
    raw = str(config.get("sessions.directory", "~/.config/kitty/sessions"))
    return [Path(os.path.expandvars(raw)).expanduser()]


def save_dir(config: Config, tracked: bool = False) -> Path:
    if tracked:
        return configured_dirs(config)[0]
    return state_dir() / "sessions"


def search_dirs(config: Config) -> list[Path]:
    dirs = [save_dir(config, tracked=False), *configured_dirs(config)]
    seen: set[Path] = set()
    out = []
    for directory in dirs:
        resolved = directory.expanduser()
        if resolved not in seen:
            seen.add(resolved)
            out.append(resolved)
    return out


def resolve_session(name: str, config: Config, tracked: bool = False) -> Path:
    name = validate_name(name)
    candidates = (
        [save_dir(config, tracked=True) / f"{name}.kitty-session"]
        if tracked
        else [d / f"{name}.kitty-session" for d in search_dirs(config)]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise KittyToolsError(f"session not found: {name} (searched: {', '.join(str(c.parent) for c in candidates)})")


def list_sessions(config: Config) -> list[dict]:
    items: dict[str, dict] = {}
    for directory in search_dirs(config):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.kitty-session")):
            name = path.name[: -len(".kitty-session")]
            try:
                stat = path.stat()
            except OSError:
                continue
            items[name] = {
                "name": name,
                "path": str(path),
                "mtime": int(stat.st_mtime),
                "size": stat.st_size,
                "tracked": directory in configured_dirs(config),
            }
    return sorted(items.values(), key=lambda item: item["mtime"], reverse=True)


# ---------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------

def build_save_argv(directory: Path, name: str) -> list[str]:
    return [
        "kitten", "@", "action", "save_as_session",
        "--save-only", "--base-dir", str(directory), name,
    ]


def _capture_metadata(path: Path, config: Config) -> dict:
    meta = {
        "name": path.stem,
        "path": str(path),
        "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "os_windows": 0,
        "tabs": 0,
        "windows": 0,
        "cwds": [],
        "tmux_sessions": tmux_sessions(),
    }
    try:
        data = kitty_ls()
        windows = list(iter_windows(data))
        meta["os_windows"] = len(data.get("os-windows", []))
        meta["tabs"] = sum(len(osw.get("tabs", [])) for osw in data.get("os-windows", []))
        meta["windows"] = len(windows)
        meta["cwds"] = sorted({w.get("cwd") for w in windows if w.get("cwd")})
    except KittyToolsError as exc:
        warn(f"could not read kitty state for metadata: {exc}", config)
    return meta


def cmd_save(args: argparse.Namespace, config: Config) -> int:
    name = validate_name(args.name or time.strftime("auto-%Y%m%d-%H%M%S"))
    directory = save_dir(config, tracked=args.tracked)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        directory.chmod(0o700)
    except OSError:
        pass
    target = directory / f"{name}.kitty-session"
    if target.exists() and not args.force:
        raise KittyToolsError(f"{target} exists; pass --force to overwrite")

    # The native action writes <base-dir>/<name> without an extension.
    temp_name = f".{name}.{os.getpid()}"
    argv = build_save_argv(directory, temp_name)
    proc = run_cmd(argv, timeout=20)
    if proc.returncode != 0:
        raise KittyToolsError(f"save_as_session failed: {(proc.stderr or '').strip()[:400]}")
    produced = directory / temp_name
    if not produced.exists():
        raise KittyToolsError("kitty did not write a session file")
    produced.chmod(0o600)
    os.replace(produced, target)
    meta = _capture_metadata(target, config)
    atomic_write_json(target.with_suffix(".json"), meta)
    _prune(directory, int(config.get("sessions.max_files", 50)))
    info(f"saved {target}")
    if meta["tmux_sessions"]:
        info(f"tmux sessions detected: {', '.join(s['name'] for s in meta['tmux_sessions'])}")
        info(f"reattach with: kitty-tools session tmux-restore {name}")
    return 0


def _prune(directory: Path, keep: int) -> None:
    if keep <= 0:
        return
    files = sorted(directory.glob("*.kitty-session"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        for target in (old, Path(str(old) + ".json")):
            try:
                target.unlink()
            except OSError:
                pass


def cmd_restore(args: argparse.Namespace, config: Config) -> int:
    path = resolve_session(args.name, config, tracked=args.tracked)
    if not which("kitten"):
        raise KittyToolsError("kitten is required to restore a session")
    # goto_session opens the restored layout in a new OS window.
    proc = run_cmd(["kitten", "@", "action", "goto_session", str(path)], timeout=20)
    if proc.returncode != 0:
        # Fall back to a detached kitty instance when remote control is unavailable.
        fallback = run_cmd(["kitty", "--session", str(path), "--detach"], timeout=20)
        if fallback.returncode != 0:
            raise KittyToolsError(f"goto_session failed: {(proc.stderr or '').strip()[:400]}")
    info(f"restored layout from {path}")
    meta_path = path.with_suffix(".json")
    meta = read_json(meta_path, {})
    if meta.get("tmux_sessions"):
        info("layout restored; tmux processes are not automatically reattached")
        info(f"reattach with: kitty-tools session tmux-restore {args.name}")
    return 0


def cmd_list(args: argparse.Namespace, config: Config) -> int:
    items = list_sessions(config)
    if args.json:
        print(json.dumps(items, indent=2))
        return 0
    for item in items:
        stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(item["mtime"]))
        flag = "tracked" if item["tracked"] else "state"
        print(f"{item['name']:<32} {stamp}  {item['size']:>6} B  {flag}  {item['path']}")
    return 0


def cmd_show(args: argparse.Namespace, config: Config) -> int:
    path = resolve_session(args.name, config, tracked=args.tracked)
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_delete(args: argparse.Namespace, config: Config) -> int:
    path = resolve_session(args.name, config, tracked=args.tracked)
    if not confirm(f"Delete {path} and its metadata?", assume_yes=args.yes):
        return 1
    for target in (path, path.with_suffix(".json")):
        try:
            target.unlink()
        except OSError:
            pass
    info(f"deleted {path}")
    return 0


# ---------------------------------------------------------------------------
# tmux integration (process persistence)
# ---------------------------------------------------------------------------

def tmux_sessions() -> list[dict]:
    if not which("tmux"):
        return []
    proc = run_cmd(
        ["tmux", "list-sessions", "-F", "#{session_name}\t#{session_path}\t#{session_windows}"],
        timeout=5,
    )
    if proc.returncode != 0:
        return []
    sessions = []
    for line in (proc.stdout or "").splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        name, path, count = parts[0], parts[1], parts[2]
        if not NAME_RE.match(name):
            continue
        sessions.append({"name": name, "path": path, "windows": int(count) if count.isdigit() else 0})
    return sessions


def cmd_tmux_save(args: argparse.Namespace, config: Config) -> int:
    name = validate_name(args.name or time.strftime("tmux-%Y%m%d-%H%M%S"))
    sessions = tmux_sessions()
    path = state_path("sessions") / f"{name}.tmux.json"
    atomic_write_json(path, {"name": name, "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "sessions": sessions})
    info(f"saved {len(sessions)} tmux session(s) to {path}")
    return 0


def cmd_tmux_restore(args: argparse.Namespace, config: Config) -> int:
    name = validate_name(args.name)
    path = state_path("sessions") / f"{name}.tmux.json"
    data = read_json(path, None)
    if not data:
        # Fall back to the sidecar written next to a kitty session.
        for directory in search_dirs(config):
            candidate = directory / f"{name}.json"
            meta = read_json(candidate, None)
            if meta and meta.get("tmux_sessions"):
                data = {"sessions": meta["tmux_sessions"]}
                break
    if not data:
        raise KittyToolsError(f"no tmux snapshot for {name}")
    live = {s["name"] for s in tmux_sessions()}
    launched = 0
    for session in data.get("sessions", []):
        sname = session.get("name", "")
        if not NAME_RE.match(sname) or sname not in live:
            continue
        argv = ["kitten", "@", "launch", "--type=tab", "--title", f"tmux: {sname}", "--", "tmux", "attach", "-t", sname]
        proc = run_cmd(argv, timeout=15)
        if proc.returncode == 0:
            launched += 1
        else:
            warn(f"could not attach {sname}: {(proc.stderr or '').strip()[:200]}")
    info(f"reattached {launched} tmux session(s)")
    return 0 if launched else 1


def cmd_status(args: argparse.Namespace, config: Config) -> int:
    try:
        data = kitty_ls()
        windows = list(iter_windows(data))
        print(f"os_windows: {len(data.get('os-windows', []))}")
        print(f"tabs: {sum(len(o.get('tabs', [])) for o in data.get('os-windows', []))}")
        print(f"windows: {len(windows)}")
    except KittyToolsError as exc:
        print(f"kitty: unavailable ({exc})")
    sessions = tmux_sessions()
    print(f"tmux_sessions: {len(sessions)}")
    for session in sessions:
        print(f"  {session['name']}  {session['path']}  windows={session['windows']}")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="session_command", required=True)

    p = sub.add_parser("save", help="save windows, tabs, layouts and cwd")
    p.add_argument("name", nargs="?")
    p.add_argument("--force", action="store_true")
    p.add_argument("--tracked", action="store_true", help="save into ~/.config/kitty/sessions (dotfiles)")
    p.set_defaults(func=cmd_save)

    p = sub.add_parser("restore", help="restore a saved layout in a new OS window")
    p.add_argument("name")
    p.add_argument("--tracked", action="store_true")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("list", help="list saved sessions")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="print a session file")
    p.add_argument("name")
    p.add_argument("--tracked", action="store_true")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("delete", help="delete a session")
    p.add_argument("name")
    p.add_argument("--tracked", action="store_true")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_delete)

    p = sub.add_parser("status", help="show current kitty and tmux state")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("tmux-save", help="snapshot live tmux sessions")
    p.add_argument("name", nargs="?")
    p.set_defaults(func=cmd_tmux_save)

    p = sub.add_parser("tmux-restore", help="reattach live tmux sessions in new tabs")
    p.add_argument("name")
    p.set_defaults(func=cmd_tmux_restore)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
