"""Unified ``kitty-tools`` command line interface.

Feature modules are discovered from sidecar JSON files and imported only when
their command is actually used.  Startup therefore costs a directory listing,
not the import of every feature (and never a network or daemon call).
"""

from __future__ import annotations

import argparse
import importlib
import sys
from typing import Any, Sequence

from . import __version__
from .config import ConfigError, load_config
from .core import (
    COMMANDS,
    cmd_bench,
    cmd_config,
    cmd_doctor,
    cmd_features,
    cmd_install,
    cmd_rollback,
    cmd_uninstall,
    cmd_version,
    discover_features,
    resolve_feature,
)
from .util import KittyToolsError, error, info

EPILOG = """\
Examples:
  kitty-tools doctor
  kitty-tools features
  kitty-tools remote edit host:/etc/hosts
  kitty-tools browser open https://example.com
  kitty-tools ssh connect server

Feature modules are loaded lazily.  Run `kitty-tools features` for the status
matrix and `kitty-tools <command> --help` for feature-specific help.
"""


def _add_core_parsers(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("features", help=COMMANDS["features"])
    p.add_argument("--json", action="store_true", help="machine-readable output")

    p = sub.add_parser("doctor", help=COMMANDS["doctor"])
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--strict", action="store_true", help="exit non-zero on warnings too")

    p = sub.add_parser("bench", help=COMMANDS["bench"])
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--repeat", type=int, default=3, help="samples per metric (default 3)")
    p.add_argument("--idle-seconds", type=float, default=3.0, help="idle CPU sample window (default 3s)")
    p.add_argument("--no-idle", action="store_true", help="skip the idle CPU sample")
    p.add_argument("--startup", action="store_true", help="also launch a hidden kitty (slower)")
    p.add_argument("--save-baseline", action="store_true", help="save this run as a baseline in state")
    p.add_argument("--fail-on-regression", action="store_true", help="exit 1 if a regression is detected")

    p = sub.add_parser("install", help=COMMANDS["install"])
    p.add_argument("--dry-run", action="store_true", help="show what would happen")
    p.add_argument("--yes", action="store_true", help="assume yes for prompts")
    p.add_argument("--config-path", help="override ~/.config/kitty/toolkit.toml")

    p = sub.add_parser("uninstall", help=COMMANDS["uninstall"])
    p.add_argument("--yes", action="store_true", help="assume yes for prompts")
    p.add_argument("--purge", action="store_true", help="also remove state (forwards, events, snapshots)")
    p.add_argument("--config-path", help="override ~/.config/kitty/toolkit.toml")

    p = sub.add_parser("rollback", help=COMMANDS["rollback"])
    p.add_argument("--list", action="store_true", help="list snapshots")
    p.add_argument("--to", help="snapshot name (or unique prefix); default: latest")
    p.add_argument("--yes", action="store_true", help="assume yes for prompts")
    p.add_argument("--config-path", help="override ~/.config/kitty/toolkit.toml")

    p = sub.add_parser("config", help=COMMANDS["config"])
    p.add_argument("action", nargs="?", default="show", choices=["show", "path", "get", "validate"])
    p.add_argument("key", nargs="?", help="dotted key for `config get`")

    p = sub.add_parser("version", help=COMMANDS["version"])
    p.add_argument("--json", action="store_true", help="machine-readable output")


def _feature_stub(sub: argparse._SubParsersAction, spec: dict[str, Any], *, real: bool) -> argparse.ArgumentParser:
    aliases = spec.get("aliases", [])
    parser = sub.add_parser(
        spec["command"],
        help=spec.get("summary", ""),
        description=spec.get("summary", ""),
        aliases=aliases,
        add_help=not real,
    )
    if real:
        module = importlib.import_module(spec["module"])
        module.add_arguments(parser)
    return parser


def build_parser(command: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kitty-tools",
        description="Modular kitty terminal toolkit: remote files, browser, SSH, ports, images, sessions and agents.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"kitty-tools {__version__}")
    parser.add_argument("--config", metavar="PATH", help="toolkit TOML config (default: ~/.config/kitty/toolkit.toml)")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    _add_core_parsers(sub)
    specs = discover_features()
    if command:
        spec = resolve_feature(command)
        if spec:
            _feature_stub(sub, spec, real=True)
    else:
        for spec in specs:
            _feature_stub(sub, spec, real=False)
    return parser


def _detect_command(argv: Sequence[str]) -> str | None:
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--config":
            i += 2
            continue
        if arg.startswith("-"):
            i += 1
            continue
        return arg
    return None


def _normalize_command(argv: list[str]) -> tuple[list[str], str | None]:
    command = _detect_command(argv)
    spec = resolve_feature(command)
    if not spec:
        return argv, command
    if command != spec["command"]:
        argv = [spec["command"] if item == command else item for item in argv]
    return argv, spec["command"]


def _dispatch(command: str, args: Any, config: Any) -> int:
    if command == "features":
        return cmd_features(args, config)
    if command == "doctor":
        return cmd_doctor(args, config)
    if command == "bench":
        return cmd_bench(args, config)
    if command == "install":
        return cmd_install(args, config)
    if command == "uninstall":
        return cmd_uninstall(args, config)
    if command == "rollback":
        return cmd_rollback(args, config)
    if command == "config":
        return cmd_config(args, config)
    if command == "version":
        return cmd_version(args, config)

    spec = resolve_feature(command)
    if not spec:
        raise KittyToolsError(f"unknown command: {command}")
    if not config.feature_enabled(spec["name"]):
        error(f"feature '{spec['name']}' is disabled in {config.path or 'the configuration'}")
        return 2
    module = importlib.import_module(spec["module"])
    result = module.run(args, config)
    return int(result or 0)


def main(argv: Sequence[str] | None = None) -> int:
    original = list(sys.argv[1:] if argv is None else argv)
    argv, command = _normalize_command(original)
    parser = build_parser(command)
    if not argv:
        parser.print_help()
        return 0
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    if not args.command:
        parser.print_help()
        return 0
    try:
        config = load_config(getattr(args, "config", None))
        return _dispatch(args.command, args, config)
    except ConfigError as exc:
        error(f"configuration error: {exc}")
        return 2
    except KittyToolsError as exc:
        error(f"kitty-tools: {exc}")
        return 1
    except KeyboardInterrupt:
        error("interrupted")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
