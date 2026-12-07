"""Discover remote listening ports and forward them over the existing SSH master.

Only loopback bindings are created.  The scan runs a fixed remote command and
parses its text; no remote shell is built from user input.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

from ..config import Config
from ..util import (
    KittyToolsError,
    confirm,
    info,
    read_json,
    run as run_cmd,
    ssh_options,
    ssh_run,
    state_path,
    validate_host,
    warn,
    which,
)

STATE_NAME = "ports.json"
SCAN_SCRIPT = "ss -ltnH 2>/dev/null || netstat -ltn 2>/dev/null"

# Optional integration with the ssh-persistence feature when it is merged.
try:  # pragma: no cover - exercised in the integration worktree
    from . import ssh_persistence as _ssh_state
except Exception:  # noqa: BLE001 - feature may be absent on a standalone branch
    _ssh_state = None


def parse_ss(output: str) -> list[dict]:
    """Parse `ss -ltnH` / `netstat -ltn` output into records."""
    ports: dict[int, dict] = {}
    for line in output.splitlines():
        line = line.strip()
        if not line or line.lower().startswith(("netid", "proto", "active")):
            continue
        fields = line.split()
        if not fields:
            continue
        # ss: State Recv-Q Send-Q Local:Port Peer:Port [process]
        # netstat: tcp 0 0 0.0.0.0:22 0.0.0.0:* LISTEN
        address = None
        for field in fields:
            if re.search(r":\d+$", field):
                address = field
                break
        if not address:
            continue
        host, _, port_text = address.rpartition(":")
        try:
            port = int(port_text)
        except ValueError:
            continue
        if not (0 < port <= 65535):
            continue
        process = ""
        match = re.search(r'users:\(\("([^"]+)"', line)
        if match:
            process = match.group(1)
        record = ports.setdefault(port, {"port": port, "addresses": [], "process": process})
        if host not in record["addresses"]:
            record["addresses"].append(host)
        if process and not record["process"]:
            record["process"] = process
    return [ports[p] for p in sorted(ports)]


def _fallback_state() -> dict:
    data = read_json(state_path(STATE_NAME), {"hosts": {}})
    if not isinstance(data, dict) or not isinstance(data.get("hosts"), dict):
        return {"hosts": {}}
    return data


def _saved_forwards(host: str) -> list[dict]:
    if _ssh_state is not None:
        state = _ssh_state.load_state()
        return list(state.get("hosts", {}).get(host, {}).get("forwards", []))
    return list(_fallback_state().get("hosts", {}).get(host, {}).get("forwards", []))


def _save_forward(host: str, item: dict) -> bool:
    if _ssh_state is not None:
        return _ssh_state.add_forward(host, item)
    state = _fallback_state()
    entry = state.setdefault("hosts", {}).setdefault(host, {})
    entry.setdefault("forwards", [])
    key = (item["bind"], item["port"], item["target_host"], item["target_port"])
    if any((x["bind"], x["port"], x["target_host"], x["target_port"]) == key for x in entry["forwards"]):
        return False
    entry["forwards"].append(item)
    from ..util import atomic_write_json
    atomic_write_json(state_path(STATE_NAME), state)
    return True


def _remove_forward(host: str, port: int) -> bool:
    if _ssh_state is not None:
        # Remove by local port: the remote target port may differ.
        state = _ssh_state.load_state()
        entry = state.setdefault("hosts", {}).setdefault(host, {})
        before = len(entry.get("forwards", []))
        entry["forwards"] = [x for x in entry.get("forwards", []) if int(x.get("port", -1)) != port]
        if len(entry["forwards"]) != before:
            _ssh_state.save_state(state)
        return len(entry["forwards"]) != before
    state = _fallback_state()
    entry = state.setdefault("hosts", {}).setdefault(host, {})
    before = len(entry.get("forwards", []))
    entry["forwards"] = [x for x in entry.get("forwards", []) if x.get("port") != port]
    from ..util import atomic_write_json
    atomic_write_json(state_path(STATE_NAME), state)
    return len(entry["forwards"]) != before


def forward_record(local_port: int, remote_port: int, bind: str = "127.0.0.1") -> dict:
    return {"bind": bind, "port": local_port, "target_host": "localhost", "target_port": remote_port}


def forward_arg(item: dict) -> str:
    return f"{item['bind']}:{item['port']}:{item['target_host']}:{item['target_port']}"


def ssh_forward(host: str, item: dict, config: Config, *, cancel: bool = False) -> None:
    argv = [
        "ssh", *ssh_options(config),
        "-O", "cancel" if cancel else "forward",
        "-L", forward_arg(item),
        "--", host,
    ]
    proc = run_cmd(argv, timeout=15)
    if proc.returncode != 0:
        raise KittyToolsError(f"ssh forward failed: {(proc.stderr or '').strip()[:400]}")


def cmd_scan(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    proc = ssh_run(host, ["sh", "-c", SCAN_SCRIPT], config, timeout=30)
    if proc.returncode != 0 and not proc.stdout.strip():
        raise KittyToolsError(f"cannot scan {host}: {(proc.stderr or '').strip()[:400]}")
    records = parse_ss(proc.stdout or "")
    if args.json:
        print(json.dumps(records, indent=2))
    else:
        if not records:
            info("no listening TCP ports found")
            return 0
        for record in records:
            addrs = ", ".join(record["addresses"])
            proc_name = f"  {record['process']}" if record["process"] else ""
            print(f"{record['port']:>5}  {addrs}{proc_name}")
    if args.pick:
        return _pick_and_forward(host, records, config)
    return 0


def _pick_and_forward(host: str, records: list[dict], config: Config) -> int:
    if not which("fzf"):
        raise KittyToolsError("--pick requires fzf; run without --pick to list ports")
    candidates = "\n".join(f"{r['port']}\t{', '.join(r['addresses'])}\t{r['process']}" for r in records)
    proc = subprocess.run(
        ["fzf", "--multi", "--header", f"ports on {host} (TAB selects, ENTER forwards)"],
        input=candidates, text=True, capture_output=True,
    )
    if proc.returncode != 0:
        return 1
    selected = []
    for line in proc.stdout.splitlines():
        try:
            selected.append(int(line.split("\t", 1)[0]))
        except ValueError:
            continue
    for port in selected:
        item = forward_record(port, port)
        ssh_forward(host, item, config)
        _save_forward(host, item)
        print(f"http://localhost:{port}/")
    return 0


def cmd_forward(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    remote_port = int(args.port)
    local_port = int(args.local_port or remote_port)
    for port in (remote_port, local_port):
        if not (1 <= port <= 65535):
            raise KittyToolsError("ports must be between 1 and 65535")
    if args.bind not in ("127.0.0.1", "localhost"):
        raise KittyToolsError("refusing non-loopback bind")
    item = forward_record(local_port, remote_port, args.bind)
    if args.ask and not confirm(f"Forward {host}:{remote_port} to {args.bind}:{local_port}?"):
        return 1
    ssh_forward(host, item, config)
    saved = _save_forward(host, item)
    info(f"forwarding {args.bind}:{local_port} -> {host}:localhost:{remote_port} (saved: {'yes' if saved else 'already'})")
    print(f"http://localhost:{local_port}/")
    return 0


def cmd_list(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    forwards = _saved_forwards(host)
    if args.json:
        print(json.dumps(forwards, indent=2))
    else:
        for item in forwards:
            print(forward_arg(item))
    return 0


def cmd_close(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    port = int(args.port)
    # Use the saved target port so `--local-port` forwards cancel correctly.
    item = next((f for f in _saved_forwards(host) if int(f.get("port", -1)) == port), None)
    if item is None:
        item = forward_record(port, port)
    try:
        ssh_forward(host, item, config, cancel=True)
    except KittyToolsError as exc:
        warn(str(exc))
    _remove_forward(host, port)
    info(f"closed forward on localhost:{port}")
    return 0


def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="ports_command", required=True)

    p = sub.add_parser("scan", help="list remote listening TCP ports")
    p.add_argument("host")
    p.add_argument("--json", action="store_true")
    p.add_argument("--pick", action="store_true", help="select ports with fzf and forward them")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("forward", help="forward one remote port over the SSH master")
    p.add_argument("host")
    p.add_argument("port", type=int)
    p.add_argument("--local-port", type=int)
    p.add_argument("--bind", default="127.0.0.1")
    p.add_argument("--ask", action="store_true")
    p.set_defaults(func=cmd_forward)

    p = sub.add_parser("list", help="list saved forwards")
    p.add_argument("host")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("close", help="cancel a forwarded local port")
    p.add_argument("host")
    p.add_argument("port", type=int)
    p.set_defaults(func=cmd_close)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
