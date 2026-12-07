"""Agent notifications, command completion tracking and remote approvals.

Everything is event-driven: the shell hook appends one TSV line per command and
only spawns `kitten notify` for failures or long-running commands.  Permission
requests are files in a 0700 state directory; they can be approved locally or
from a mobile SSH session with `kitty-tools agent approve ID`.  No listener is
opened and no payload from an agent hook is ever executed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import time
from pathlib import Path

from ..config import Config, state_dir
from ..util import (
    KittyToolsError,
    atomic_write_json,
    atomic_write_text,
    info,
    read_json,
    run as run_cmd,
    table,
    which,
    warn,
)

ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
MAX_HOOK_BYTES = 65536


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------

def agent_dir() -> Path:
    path = state_dir() / "agent"
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


def events_path(config: Config) -> Path:
    raw = config.get("agent.state_file", "")
    return Path(raw).expanduser() if raw else agent_dir() / "events.tsv"


def _clean(text: str, limit: int = 2000) -> str:
    return text.replace("\t", " ").replace("\n", " ").replace("\r", " ")[:limit]


def append_event(config: Config, exit_code: int, seconds: float, command: str, cwd: str | None = None) -> None:
    path = events_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    line = "\t".join((
        str(int(time.time())),
        str(int(exit_code)),
        f"{float(seconds):.1f}",
        _clean(cwd or os.getcwd(), 500),
        _clean(command, 2000),
    ))
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    _prune_events(path, int(config.get("agent.max_events", 500)))


def _prune_events(path: Path, keep: int) -> None:
    if keep <= 0:
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    if len(lines) <= keep * 2:
        return
    atomic_write_text(path, "\n".join(lines[-keep:]) + "\n")


def read_events(config: Config, limit: int = 20) -> list[dict]:
    path = events_path(config)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events = []
    for line in lines[-limit:]:
        parts = line.split("\t", 4)
        if len(parts) != 5:
            continue
        try:
            events.append({
                "timestamp": int(parts[0]),
                "exit": int(parts[1]),
                "seconds": float(parts[2]),
                "cwd": parts[3],
                "command": parts[4],
            })
        except ValueError:
            continue
    return events


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------

def notify_argv(
    title: str,
    body: str = "",
    *,
    urgency: str = "normal",
    icon: str | None = None,
    buttons: list[str] | None = None,
    wait: bool = False,
    identifier: str | None = None,
) -> list[str]:
    argv = ["kitten", "notify", "--app-name", "kitty-tools", "--urgency", urgency]
    if icon:
        argv += ["--icon", icon]
    if identifier:
        argv += ["--identifier", identifier]
    if wait:
        argv += ["--wait-till-closed"]
    for button in buttons or []:
        argv += ["--button", button]
    argv.append(title)
    if body:
        argv.append(body)
    return argv


def notify(
    title: str,
    body: str = "",
    *,
    urgency: str = "normal",
    icon: str | None = None,
    buttons: list[str] | None = None,
    wait: bool = False,
    identifier: str | None = None,
) -> str:
    if not which("kitten"):
        warn("kitten is not available; notification skipped")
        return ""
    argv = notify_argv(title, body, urgency=urgency, icon=icon, buttons=buttons, wait=wait, identifier=identifier)
    proc = run_cmd(argv, timeout=300 if wait else 15)
    if proc.returncode != 0:
        raise KittyToolsError(f"notification failed: {(proc.stderr or '').strip()[:300]}")
    return (proc.stdout or "").strip()


def cmd_notify(args: argparse.Namespace, config: Config) -> int:
    result = notify(
        args.title,
        " ".join(args.body or []),
        urgency=args.urgency,
        icon=args.icon,
        buttons=args.button or None,
        wait=args.wait,
        identifier=args.identifier,
    )
    if result:
        print(result)
    return 0


def cmd_hook(args: argparse.Namespace, config: Config) -> int:
    raw = sys.stdin.buffer.read(MAX_HOOK_BYTES + 1)
    if len(raw) > MAX_HOOK_BYTES:
        raise KittyToolsError("hook payload is too large")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KittyToolsError("hook payload must be JSON on stdin") from exc
    if not isinstance(payload, dict):
        raise KittyToolsError("hook payload must be a JSON object")
    event = str(payload.get("event") or payload.get("hook_event_name") or "agent")
    title = payload.get("title")
    if not isinstance(title, str) or not title:
        title = "Agent needs attention" if any(k in event.lower() for k in ("permission", "approval", "blocked")) else "Agent event"
    body = payload.get("message") or payload.get("body") or payload.get("detail") or ""
    if not isinstance(body, str):
        body = json.dumps(body, indent=2)[:4000]
    urgency = "critical" if any(k in event.lower() for k in ("permission", "approval", "blocked", "error")) else "normal"
    notify(title, body, urgency=urgency, icon="dialog-question" if urgency == "critical" else "info")
    return 0


def cmd_ask(args: argparse.Namespace, config: Config) -> int:
    if not which("kitten"):
        raise KittyToolsError("kitten is required for interactive approval")
    argv = ["kitten", "ask", "--type", args.kind, "--message", args.message]
    if args.title:
        argv += ["--title", args.title]
    for choice in args.choice or []:
        argv += ["--choice", choice]
    proc = subprocess.run(argv, text=True, capture_output=True)
    answer = (proc.stdout or "").strip().lower()
    if args.kind == "yesno":
        return 0 if answer in ("y", "yes") else 1
    print(answer)
    return 0 if proc.returncode == 0 else 1


# ---------------------------------------------------------------------------
# Permission request queue
# ---------------------------------------------------------------------------

def requests_dir() -> Path:
    path = agent_dir() / "requests"
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(0o700)
    except OSError:
        pass
    return path


def validate_id(request_id: str) -> str:
    if not ID_RE.match(request_id or ""):
        raise KittyToolsError("request id must be 4-64 chars: letters, digits, _ or -")
    return request_id


def request_path(request_id: str) -> Path:
    return requests_dir() / f"{validate_id(request_id)}.json"


def decision_path(request_id: str) -> Path:
    return requests_dir() / f"{validate_id(request_id)}.decision.json"


def cmd_request(args: argparse.Namespace, config: Config) -> int:
    request_id = args.id or secrets.token_hex(8)
    validate_id(request_id)
    body = " ".join(args.body or [])
    record = {
        "id": request_id,
        "title": args.title,
        "body": body,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "cwd": os.getcwd(),
        "ssh": os.environ.get("SSH_CONNECTION", ""),
        "status": "pending",
    }
    atomic_write_json(request_path(request_id), record)
    notify(
        args.title,
        body or f"Request {request_id} is pending approval",
        urgency="critical",
        icon="dialog-question",
        buttons=["Approve", "Deny"],
        identifier=f"kitty-tools-{request_id}",
    )
    print(request_id)
    if args.wait:
        return 0 if wait_for_decision(request_id, args.timeout) == "approved" else 1
    return 0


def cmd_decide(args: argparse.Namespace, config: Config) -> int:
    request_id = validate_id(args.id)
    record = read_json(request_path(request_id), None)
    if not record:
        raise KittyToolsError(f"unknown request: {request_id}")
    decision = {
        "id": request_id,
        "decision": "approved" if args.decision == "approve" else "denied",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "by": os.environ.get("SSH_CONNECTION", "local"),
    }
    atomic_write_json(decision_path(request_id), decision)
    record["status"] = decision["decision"]
    atomic_write_json(request_path(request_id), record)
    info(f"{request_id}: {decision['decision']}")
    return 0


def pending_requests() -> list[dict]:
    items = []
    for path in sorted(requests_dir().glob("*.json")):
        if path.name.endswith(".decision.json"):
            continue
        data = read_json(path, None)
        if not isinstance(data, dict):
            continue
        if not decision_path(path.stem).exists() and data.get("status") == "pending":
            items.append(data)
    return items


def decision_for(request_id: str) -> str | None:
    data = read_json(decision_path(request_id), None)
    if isinstance(data, dict) and data.get("decision") in ("approved", "denied"):
        return data["decision"]
    return None


def wait_for_decision(request_id: str, timeout: float) -> str:
    deadline = time.time() + max(0.0, timeout)
    while time.time() < deadline:
        decision = decision_for(request_id)
        if decision:
            return decision
        time.sleep(0.25)
    return "timeout"


def cmd_pending(args: argparse.Namespace, config: Config) -> int:
    items = pending_requests()
    if args.json:
        print(json.dumps(items, indent=2))
        return 0
    rows = [[i["id"], i["created_at"], i["title"], i.get("body", "")[:60]] for i in items]
    print(table(rows, ["ID", "CREATED", "TITLE", "BODY"]) if rows else "no pending requests")
    return 0


def cmd_decision(args: argparse.Namespace, config: Config) -> int:
    result = decision_for(validate_id(args.id))
    print(result or "pending")
    return 0 if result == "approved" else 1 if result == "denied" else 2


def cmd_wait(args: argparse.Namespace, config: Config) -> int:
    result = wait_for_decision(validate_id(args.id), args.timeout)
    print(result)
    return 0 if result == "approved" else 1 if result == "denied" else 2


# ---------------------------------------------------------------------------
# Status and shell integration
# ---------------------------------------------------------------------------

def cmd_status(args: argparse.Namespace, config: Config) -> int:
    events = read_events(config, args.limit)
    pending = pending_requests()
    if args.json:
        print(json.dumps({"events": events, "pending": pending}, indent=2))
        return 0
    if events:
        rows = []
        for event in events:
            stamp = time.strftime("%H:%M:%S", time.localtime(event["timestamp"]))
            status = "ok" if event["exit"] == 0 else f"exit {event['exit']}"
            rows.append([stamp, status, f"{event['seconds']:.1f}s", event["command"][:60]])
        print(table(rows, ["TIME", "STATUS", "DURATION", "COMMAND"]))
    else:
        print("no command events recorded")
    print(f"pending approvals: {len(pending)}")
    for item in pending:
        print(f"  {item['id']}  {item['title']}")
    return 0


def cmd_done(args: argparse.Namespace, config: Config) -> int:
    append_event(config, args.exit_code, args.seconds, args.command, args.cwd)
    if args.notify:
        if args.exit_code != 0 or (args.seconds >= float(config.get("agent.notify_min_seconds", 10)) and config.get("agent.notify_on_failure", True)):
            command = _clean(args.command, 200)
            notify(
                f"Command finished (exit {args.exit_code})",
                f"{command} ({args.seconds:.1f}s)",
                urgency="normal" if args.exit_code else "low",
            )
    return 0


def shell_init(config: Config) -> str:
    min_seconds = int(config.get("agent.notify_min_seconds", 10))
    notify_failure = "1" if config.get("agent.notify_on_failure", True) else "0"
    events = shlex.quote(str(events_path(config)))
    return f"""\
# kitty-tools agent shell integration (bash). Optional; remove to disable.
if [ -n "${{KITTY_WINDOW_ID:-}}" ] && [ -z "${{__KITTY_TOOLS_AGENT_LOADED:-}}" ]; then
  __KITTY_TOOLS_AGENT_LOADED=1
  __KT_EVENTS={events}
  __KT_MIN={min_seconds}
  __KT_NOTIFY_FAILURE={notify_failure}
  mkdir -p -- "$(dirname -- "$__KT_EVENTS")" 2>/dev/null
  chmod 700 -- "$(dirname -- "$__KT_EVENTS")" 2>/dev/null
  __kt_preexec() {{ [ -n "${{__kt_in_prompt:-}}" ] && return; __kt_start=$SECONDS; __kt_cmd=$BASH_COMMAND; }}
  __kt_prompt() {{
    local rc=$? dur cmd
    __kt_in_prompt=1
    if [ -n "${{__kt_start:-}}" ]; then
      dur=$((SECONDS-__kt_start)); cmd=${{__kt_cmd:-}}
      cmd=${{cmd//$'\\t'/ }}; cmd=${{cmd//$'\\n'/ }}
      printf '%s\\t%s\\t%s\\t%s\\t%s\\n' "$(printf '%(%s)T' -1)" "$rc" "$dur" "$PWD" "$cmd" >> "$__KT_EVENTS" 2>/dev/null
      if command -v kitten >/dev/null 2>&1 && [ "${{cmd#kitty-tools}}" = "$cmd" ]; then
        if [ "$rc" -ne 0 ] && [ "$__KT_NOTIFY_FAILURE" = 1 ]; then
          ( kitten notify --app-name kitty-tools --urgency normal "Command failed (exit $rc)" "$cmd (${{dur}}s)" >/dev/null 2>&1 & ) 2>/dev/null
        elif [ "$dur" -ge "$__KT_MIN" ]; then
          ( kitten notify --app-name kitty-tools --urgency low "Command finished" "$cmd (${{dur}}s)" >/dev/null 2>&1 & ) 2>/dev/null
        fi
      fi
    fi
    __kt_start=; __kt_cmd=; __kt_in_prompt=
  }}
  trap '__kt_preexec' DEBUG
  PROMPT_COMMAND="__kt_prompt${{PROMPT_COMMAND:+;$PROMPT_COMMAND}}"
fi
"""


def cmd_shell_init(args: argparse.Namespace, config: Config) -> int:
    print(shell_init(config))
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="agent_command", required=True)

    p = sub.add_parser("notify", help="send a desktop notification (works over SSH)")
    p.add_argument("title")
    p.add_argument("body", nargs="*")
    p.add_argument("--urgency", choices=["low", "normal", "critical"], default="normal")
    p.add_argument("--icon")
    p.add_argument("--button", action="append")
    p.add_argument("--wait", action="store_true")
    p.add_argument("--identifier")
    p.set_defaults(func=cmd_notify)

    p = sub.add_parser("hook", help="consume an agent hook JSON object on stdin")
    p.set_defaults(func=cmd_hook)

    p = sub.add_parser("ask", help="interactive yes/no or choice prompt")
    p.add_argument("--kind", choices=["yesno", "choices"], default="yesno")
    p.add_argument("--message", default="Allow this action?")
    p.add_argument("--title")
    p.add_argument("--choice", action="append")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("request", help="queue a permission request and notify")
    p.add_argument("--title", default="Agent permission requested")
    p.add_argument("body", nargs="*")
    p.add_argument("--id")
    p.add_argument("--wait", action="store_true", help="wait for a decision (foreground poll)")
    p.add_argument("--timeout", type=float, default=300)
    p.set_defaults(func=cmd_request)

    for name, decision in (("approve", "approve"), ("deny", "deny")):
        p = sub.add_parser(name, help=f"{name} a pending request")
        p.add_argument("id")
        p.set_defaults(func=cmd_decide, decision=decision)

    p = sub.add_parser("pending", help="list pending requests")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pending)

    p = sub.add_parser("decision", help="print a request decision")
    p.add_argument("id")
    p.set_defaults(func=cmd_decision)

    p = sub.add_parser("wait", help="wait for a request decision")
    p.add_argument("id")
    p.add_argument("--timeout", type=float, default=300)
    p.set_defaults(func=cmd_wait)

    p = sub.add_parser("status", help="show recent command events and pending approvals")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("done", help="record a completed command (used by hooks/shells)")
    p.add_argument("--exit-code", type=int, default=0)
    p.add_argument("--seconds", type=float, default=0)
    p.add_argument("--command", default="")
    p.add_argument("--cwd")
    p.add_argument("--notify", action="store_true")
    p.set_defaults(func=cmd_done)

    p = sub.add_parser("shell-init", help="print optional bash shell integration")
    p.set_defaults(func=cmd_shell_init)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
