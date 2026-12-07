"""Small native-first quality-of-life extras.

Everything here wraps an existing kitty kitten (clipboard, themes) or kitty
remote control (send-text).  There is no daemon, no polling and no network
listener.  The only potentially destructive operation, broadcasting text to
many windows, is confirmed and rejects escape sequences.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from ..config import Config
from ..util import (
    KittyToolsError,
    confirm,
    info,
    iter_windows,
    kitty_ls,
    kitty_remote,
    which,
)

THEME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._+()-]{0,79}$")
MAX_BROADCAST = 4096


def _require_kitten() -> str:
    path = which("kitten")
    if not path:
        raise KittyToolsError("kitten is required for this command")
    return path


def clipboard_argv(*, primary: bool = False, get: bool = False, target: str | None = None) -> list[str]:
    argv = ["kitten", "clipboard"]
    if get:
        argv.append("--get-clipboard")
    else:
        argv.append("--wait-for-completion")
    if primary:
        argv.append("--use-primary")
    if target:
        argv.append(str(target))
    return argv


def cmd_copy(args: argparse.Namespace, config: Config) -> int:
    _require_kitten()
    files = [str(Path(item).expanduser()) for item in (args.files or [])]
    if not files and sys.stdin.isatty():
        raise KittyToolsError("nothing to copy: pass a file or pipe text on stdin")
    target = files[0] if len(files) == 1 else ("/dev/stdin" if not files else None)
    argv = clipboard_argv(primary=args.primary, target=target)
    if len(files) > 1:
        argv = clipboard_argv(primary=args.primary)
        argv += files
    proc = subprocess.run(argv)
    return proc.returncode


def cmd_paste(args: argparse.Namespace, config: Config) -> int:
    _require_kitten()
    target = str(Path(args.file).expanduser()) if args.file else None
    proc = subprocess.run(clipboard_argv(primary=args.primary, get=True, target=target))
    return proc.returncode


def validate_theme(name: str) -> str:
    name = (name or "").strip()
    if not THEME_RE.match(name):
        raise KittyToolsError("invalid theme name")
    return name


def themes_conf(config: Config) -> str:
    return str(config.get("extras.themes_file", "themes.conf"))


def cmd_theme(args: argparse.Namespace, config: Config) -> int:
    _require_kitten()
    if not args.name:
        raise KittyToolsError("specify a theme name, or use `kitten themes` interactively")
    name = validate_theme(args.name)
    argv = [
        "kitten", "themes",
        "--config-file-name", themes_conf(config),
        "--cache-age", "-1",
    ]
    if args.dump:
        argv += ["--dump-theme", "--reload-in", "none"]
    else:
        argv += ["--reload-in", "all"]
    argv.append(name)
    proc = subprocess.run(argv)
    return proc.returncode


def validate_broadcast_text(text: str) -> str:
    if not text:
        raise KittyToolsError("refusing to broadcast empty text")
    if len(text) > MAX_BROADCAST:
        raise KittyToolsError(f"broadcast text is limited to {MAX_BROADCAST} characters")
    if "\\" in text:
        raise KittyToolsError("refusing backslashes: kitty remote control interprets Python escapes")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text):
        raise KittyToolsError("refusing control characters in broadcast text")
    return text


def _match_count(match: str) -> int:
    try:
        data = kitty_ls()
    except KittyToolsError:
        return 0
    windows = list(iter_windows(data))
    if match in ("all", ""):
        return len(windows)
    if match.startswith("id:"):
        wanted = match[3:]
        return sum(1 for window in windows if str(window.get("id")) == wanted)
    return len(windows)


def cmd_broadcast(args: argparse.Namespace, config: Config) -> int:
    _require_kitten()
    if not os.environ.get("KITTY_WINDOW_ID") and not args.yes:
        raise KittyToolsError("broadcast must run inside kitty (KITTY_WINDOW_ID is unset)")
    text = validate_broadcast_text(" ".join(args.text))
    match = args.match or "all"
    count = _match_count(match)
    scope = "all windows" if match == "all" else f"windows matching {match}"
    if not confirm(
        f"Broadcast to {count or 'unknown'} {scope}: {text[:80]!r}?",
        assume_yes=args.yes,
    ):
        return 1
    kitty_remote(["send-text", "--match", match, text], timeout=10)
    if not args.no_enter:
        # Send the escape-encoded Enter explicitly; the text itself stays literal.
        kitty_remote(["send-text", "--match", match, "\\r"], timeout=10)
    info(f"broadcast sent to {scope}{'' if count is None else f' ({count} windows)'}")
    return 0


def cmd_notify(args: argparse.Namespace, config: Config) -> int:
    """Convenience notification that needs no agent feature module."""
    if not which("kitten"):
        raise KittyToolsError("kitten is required for notifications")
    argv = ["kitten", "notify", "--app-name", "kitty-tools", "--urgency", args.urgency, args.title]
    if args.body:
        argv.append(" ".join(args.body))
    proc = subprocess.run(argv)
    return proc.returncode


def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="extras_command", required=True)

    p = sub.add_parser("copy", help="copy files or stdin to the clipboard")
    p.add_argument("files", nargs="*")
    p.add_argument("--primary", action="store_true", help="use the primary selection")
    p.set_defaults(func=cmd_copy)

    p = sub.add_parser("paste", help="print the clipboard (or save it to a file)")
    p.add_argument("file", nargs="?")
    p.add_argument("--primary", action="store_true")
    p.set_defaults(func=cmd_paste)

    p = sub.add_parser("theme", help="switch the kitty theme via the native themes kitten")
    p.add_argument("name", nargs="?")
    p.add_argument("--dump", action="store_true", help="print the theme instead of applying it")
    p.set_defaults(func=cmd_theme)

    p = sub.add_parser("broadcast", help="send text to several windows (confirmed)")
    p.add_argument("text", nargs="+")
    p.add_argument("--match", help="kitty window match spec (default: all)")
    p.add_argument("--no-enter", action="store_true", help="do not press Enter afterwards")
    p.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    p.set_defaults(func=cmd_broadcast)

    p = sub.add_parser("notify", help="desktop notification (works over SSH)")
    p.add_argument("title")
    p.add_argument("body", nargs="*")
    p.add_argument("--urgency", choices=["low", "normal", "critical"], default="normal")
    p.set_defaults(func=cmd_notify)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
