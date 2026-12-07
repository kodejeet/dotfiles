"""Persistent SSH connections, agent sockets and port-forward restoration.

The implementation deliberately uses OpenSSH itself: one ControlMaster per
host (``ControlPersist``) and ``ssh -O forward`` for live updates.  A reconnect
loop only recreates the *connection*; it never claims to preserve a remote
process that died with the previous connection.
"""

from __future__ import annotations

import argparse
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

from ..config import Config
from ..util import (
    KittyToolsError,
    atomic_write_json,
    atomic_write_text,
    confirm,
    control_path,
    info,
    read_json,
    run as run_cmd,
    ssh_options,
    state_path,
    validate_host,
    warn,
    which,
)

STATE_NAME = "ssh.json"


# ---------------------------------------------------------------------------
# Forward parsing and state
# ---------------------------------------------------------------------------

def parse_forward(spec: str, *, allow_remote_bind: bool = False) -> dict:
    """Parse ``[BIND:]PORT:TARGETHOST:TARGETPORT`` into a state record."""
    parts = spec.split(":")
    if len(parts) == 3:
        bind, port, target = "127.0.0.1", parts[0], parts[1:]
        target_host, target_port = target[0], target[1]
    elif len(parts) == 4:
        bind, port, target_host, target_port = parts
    else:
        raise KittyToolsError(f"invalid forward {spec!r}; use [BIND:]PORT:HOST:PORT")
    try:
        port_i, target_port_i = int(port), int(target_port)
    except ValueError as exc:
        raise KittyToolsError("forward ports must be integers") from exc
    for value in (port_i, target_port_i):
        if not (1 <= value <= 65535):
            raise KittyToolsError("forward ports must be between 1 and 65535")
    if bind not in ("127.0.0.1", "localhost"):
        if not allow_remote_bind:
            raise KittyToolsError("refusing non-loopback bind; pass --allow-remote-bind explicitly")
    if not target_host or target_host.startswith("-") or any(ch in target_host for ch in " \t\n\r/\\'\""):
        raise KittyToolsError(f"invalid forward target host: {target_host!r}")
    return {
        "bind": bind,
        "port": port_i,
        "target_host": target_host,
        "target_port": target_port_i,
    }


def forward_key(item: dict) -> tuple:
    return (item["bind"], item["port"], item["target_host"], item["target_port"])


def forward_arg(item: dict) -> str:
    return f"{item['bind']}:{item['port']}:{item['target_host']}:{item['target_port']}"


def load_state() -> dict:
    data = read_json(state_path(STATE_NAME), {"hosts": {}})
    if not isinstance(data, dict) or not isinstance(data.get("hosts"), dict):
        return {"hosts": {}}
    return data


def save_state(state: dict) -> None:
    atomic_write_json(state_path(STATE_NAME), state)


def host_entry(state: dict, host: str) -> dict:
    entry = state.setdefault("hosts", {}).setdefault(host, {})
    entry.setdefault("forwards", [])
    return entry


def add_forward(host: str, item: dict) -> bool:
    state = load_state()
    entry = host_entry(state, host)
    existing = {forward_key(x) for x in entry["forwards"]}
    if forward_key(item) in existing:
        return False
    entry["forwards"].append(item)
    entry["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    save_state(state)
    return True


def remove_forward(host: str, spec: str) -> bool:
    item = parse_forward(spec, allow_remote_bind=True)
    state = load_state()
    entry = host_entry(state, host)
    before = len(entry["forwards"])
    entry["forwards"] = [x for x in entry["forwards"] if forward_key(x) != forward_key(item)]
    save_state(state)
    return len(entry["forwards"]) != before


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

def _live_agent(path: str | Path) -> bool:
    p = Path(path)
    if not p.is_socket():
        return False
    try:
        proc = run_cmd(["ssh-add", "-l"], timeout=5, env={**os.environ, "SSH_AUTH_SOCK": str(p)})
    except KittyToolsError:
        return False
    # 0 = keys, 1 = no keys, 2 = cannot connect
    return proc.returncode in (0, 1)


def agent_status(config: Config) -> dict:
    current = os.environ.get("SSH_AUTH_SOCK")
    managed = Path(str(config.get("ssh.agent_socket", "~/.ssh/kitty-tools/agent.sock"))).expanduser()
    result = {
        "current": current,
        "current_live": bool(current and _live_agent(current)),
        "managed_socket": str(managed),
        "managed_live": _live_agent(managed),
        "pid": None,
    }
    pid_file = managed.parent / "agent.pid"
    try:
        result["pid"] = int(pid_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pass
    return result


def agent_ensure(config: Config) -> str:
    current = os.environ.get("SSH_AUTH_SOCK")
    if current and _live_agent(current):
        return current
    managed = Path(str(config.get("ssh.agent_socket", "~/.ssh/kitty-tools/agent.sock"))).expanduser()
    managed.parent.mkdir(parents=True, exist_ok=True)
    try:
        managed.parent.chmod(0o700)
    except OSError:
        pass
    if _live_agent(managed):
        return str(managed)
    if managed.exists() or managed.is_symlink():
        try:
            managed.unlink()
        except OSError:
            pass
    proc = run_cmd(["ssh-agent", "-a", str(managed)], timeout=10)
    if proc.returncode != 0:
        raise KittyToolsError(f"ssh-agent failed: {(proc.stderr or '').strip()[:300]}")
    pid = None
    for line in (proc.stdout or "").splitlines():
        if line.startswith("SSH_AGENT_PID="):
            pid = line.split("=", 1)[1].rstrip(";")
    env_file = state_path("agent.env")
    content = f'export SSH_AUTH_SOCK="{managed}"\n'
    if pid:
        content += f'export SSH_AGENT_PID="{pid}"\n'
        atomic_write_text(managed.parent / "agent.pid", pid + "\n")
    atomic_write_text(env_file, content)
    return str(managed)


def agent_stop(config: Config) -> bool:
    managed = Path(str(config.get("ssh.agent_socket", "~/.ssh/kitty-tools/agent.sock"))).expanduser()
    pid_file = managed.parent / "agent.pid"
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    # Only kill a process we can positively identify as ssh-agent.
    try:
        comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
    except OSError:
        comm = ""
    if comm != "ssh-agent":
        raise KittyToolsError(f"refusing to kill pid {pid}: not ssh-agent")
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    for path in (pid_file, managed):
        try:
            Path(path).unlink()
        except OSError:
            pass
    return True


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------

def connection_argv(host: str, config: Config, forwards: list[dict], extra: list[str]) -> list[str]:
    base = ["kitten", "ssh"] if which("kitten") else ["ssh"]
    argv = [*base, *ssh_options(config)]
    for item in forwards:
        argv += ["-L", forward_arg(item)]
    # Extra options must precede the destination; after it ssh runs a remote command.
    argv += list(extra)
    argv += ["--", host]
    return argv


def apply_forwards(host: str, config: Config, forwards: list[dict]) -> int:
    failures = 0
    for item in forwards:
        argv = [
            "ssh", *ssh_options(config),
            "-O", "forward", "-L", forward_arg(item), "--", host,
        ]
        proc = run_cmd(argv, timeout=15)
        if proc.returncode != 0:
            failures += 1
            warn(f"forward {forward_arg(item)} failed: {(proc.stderr or '').strip()[:200]}")
    return failures


def cmd_connect(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    state = load_state()
    entry = host_entry(state, host)
    stored = list(entry.get("forwards", []))
    for spec in args.forward or []:
        item = parse_forward(spec, allow_remote_bind=args.allow_remote_bind)
        if forward_key(item) not in {forward_key(x) for x in stored}:
            stored.append(item)
    if args.forward:
        entry["forwards"] = stored
        entry["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        save_state(state)

    if args.ensure_agent:
        sock = agent_ensure(config)
        os.environ["SSH_AUTH_SOCK"] = sock

    if args.browser_bridge:
        # Optional integration: delegate to the remote-browser feature if installed.
        if which("kitty-tools"):
            return subprocess.run(["kitty-tools", "browser", "connect", host]).returncode
        raise KittyToolsError("kitty-tools browser support is not installed")

    argv = connection_argv(host, config, stored, args.ssh_args)
    attempts = max(0, int(args.reconnect if args.reconnect is not None else config.get("ssh.reconnect_attempts", 2)))
    attempt = 0
    while True:
        entry["last_connected"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        save_state(state)
        proc = subprocess.run(argv)
        if proc.returncode != 255 or attempt >= attempts:
            return proc.returncode
        attempt += 1
        warn(f"connection lost; reconnecting ({attempt}/{attempts}); remote processes are not preserved")
        apply_forwards(host, config, stored)
        time.sleep(min(1.5 * attempt, 5.0))


def cmd_agent(args: argparse.Namespace, config: Config) -> int:
    if args.agent_command == "status":
        status = agent_status(config)
        for key, value in status.items():
            print(f"{key}: {value}")
        return 0 if (status["current_live"] or status["managed_live"]) else 1
    if args.agent_command == "ensure":
        sock = agent_ensure(config)
        print(f'export SSH_AUTH_SOCK="{sock}"')
        return 0
    if args.agent_command == "env":
        status = agent_status(config)
        sock = status["current"] if status["current_live"] else status["managed_socket"]
        if not (status["current_live"] or status["managed_live"]):
            raise KittyToolsError("no live agent; run `kitty-tools ssh agent ensure` first")
        print(f'export SSH_AUTH_SOCK="{sock}"')
        return 0
    if args.agent_command == "stop":
        if not confirm("Stop the managed ssh-agent?", assume_yes=args.yes):
            return 1
        return 0 if agent_stop(config) else 1
    raise KittyToolsError(f"unknown agent command: {args.agent_command}")


def cmd_forwards(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    state = load_state()
    entry = host_entry(state, host)
    if args.forwards_command == "list":
        for item in entry.get("forwards", []):
            print(forward_arg(item))
        return 0
    if args.forwards_command == "add":
        item = parse_forward(args.spec, allow_remote_bind=args.allow_remote_bind)
        added = add_forward(host, item)
        print("added" if added else "already present")
        return 0
    if args.forwards_command == "remove":
        return 0 if remove_forward(host, args.spec) else 1
    if args.forwards_command == "apply":
        return 1 if apply_forwards(host, config, entry.get("forwards", [])) else 0
    raise KittyToolsError(f"unknown forwards command: {args.forwards_command}")


def cmd_status(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    state = load_state()
    entry = host_entry(state, host)
    cp = control_path(config)
    argv = ["ssh", *ssh_options(config), "-O", "check", "--", host]
    proc = run_cmd(argv, timeout=10)
    print(f"host: {host}")
    print(f"control socket: {cp}")
    print(f"connection: {'up' if proc.returncode == 0 else 'down'}")
    print(f"forwards: {len(entry.get('forwards', []))}")
    for item in entry.get("forwards", []):
        print(f"  {forward_arg(item)}")
    return 0 if proc.returncode == 0 else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="ssh_command", required=True)

    p = sub.add_parser("connect", help="connect with a persistent control master")
    p.add_argument("host")
    p.add_argument("--reconnect", type=int, help="reconnect attempts after exit 255 (default: config)")
    p.add_argument("--forward", action="append", help="[BIND:]PORT:HOST:PORT (repeatable, saved)")
    p.add_argument("--allow-remote-bind", action="store_true", help="allow forwarding on a non-loopback address")
    p.add_argument("--ensure-agent", action="store_true", help="start/reuse the managed ssh-agent")
    p.add_argument("--browser-bridge", action="store_true", help="delegate to `kitty-tools browser connect`")
    p.add_argument("ssh_args", nargs=argparse.REMAINDER, help="extra ssh args (use -- before them)")
    p.set_defaults(func=cmd_connect)

    p = sub.add_parser("agent", help="inspect or manage a persistent ssh-agent socket")
    agent_sub = p.add_subparsers(dest="agent_command", required=True)
    agent_sub.add_parser("status", help="show current and managed agents")
    agent_sub.add_parser("ensure", help="start the managed agent if needed and print an export line")
    agent_sub.add_parser("env", help="print the export line for the live agent")
    stop = agent_sub.add_parser("stop", help="stop the managed agent")
    stop.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_agent)

    p = sub.add_parser("forwards", help="manage saved port forwards for a host")
    fsub = p.add_subparsers(dest="forwards_command", required=True)
    for name in ("list", "apply"):
        fp = fsub.add_parser(name)
        fp.add_argument("host")
    fp = fsub.add_parser("add")
    fp.add_argument("host")
    fp.add_argument("spec")
    fp.add_argument("--allow-remote-bind", action="store_true")
    fp = fsub.add_parser("remove")
    fp.add_argument("host")
    fp.add_argument("spec")
    p.set_defaults(func=cmd_forwards)

    p = sub.add_parser("status", help="show control-master and forward state")
    p.add_argument("host")
    p.set_defaults(func=cmd_status)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
