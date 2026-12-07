"""Configuration loading for kitty-tools.

Config is TOML (stdlib ``tomllib`` on Python 3.11+).  Every setting has a safe
default; a missing config file is not an error.  Unknown keys are preserved so
that a newer feature can read them, but ``validate`` reports unknown top-level
sections so typos are visible in ``kitty-tools doctor``.
"""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "general": {
        "enabled": True,
        "confirm_remote": True,
        "log_level": "info",
    },
    "features": {},
    "ssh": {
        "control_path": "~/.ssh/kitty-tools/%C",
        "control_persist": "10m",
        "server_alive_interval": 30,
        "server_alive_count_max": 3,
        "connect_timeout": 10,
        "reconnect_attempts": 2,
        "agent_socket": "~/.ssh/kitty-tools/agent.sock",
    },
    "browser": {
        "allowed_schemes": ["http", "https"],
        "socket": "",
        "open_command": "",
    },
    "ports": {
        "remote_command": "ss -ltnH",
        "local_bind": "127.0.0.1",
        "range": [1024, 65535],
    },
    "images": {
        "max_bytes": 52428800,
        "transfer_mode": "stream",
    },
    "sessions": {
        "directory": "~/.config/kitty/sessions",
        "tmux": True,
        "max_files": 50,
    },
    "agent": {
        "notify_min_seconds": 10,
        "notify_on_failure": True,
        "state_file": "",
        "max_events": 500,
    },
    "extras": {
        "history_file": "~/.bash_history",
        "broadcast_match": "",
    },
}

KNOWN_SECTIONS = set(DEFAULTS)


class ConfigError(RuntimeError):
    pass


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def state_home() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")


def default_config_path() -> Path:
    return config_home() / "kitty" / "toolkit.toml"


def state_dir() -> Path:
    p = state_home() / "kitty-tools"
    p.mkdir(parents=True, exist_ok=True)
    try:
        p.chmod(0o700)
    except OSError:
        pass
    return p


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        p = Path(base) / "kitty-tools"
    else:  # pragma: no cover - only on unusual systems
        p = Path("/tmp") / f"kitty-tools-{os.getuid()}"
    p.mkdir(parents=True, exist_ok=True)
    try:
        p.chmod(0o700)
    except OSError:
        pass
    return p


def _expand(value: Any) -> Any:
    if isinstance(value, str):
        return str(Path(os.path.expandvars(value)).expanduser()) if value.startswith("~") or "$" in value else value
    return value


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


class Config:
    def __init__(self, data: dict[str, Any], path: Path | None = None):
        self.data = data
        self.path = path

    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return _expand(cur)

    def section(self, name: str) -> dict[str, Any]:
        value = self.data.get(name, {})
        return copy.deepcopy(value) if isinstance(value, dict) else {}

    def feature_enabled(self, name: str) -> bool:
        if not self.get("general.enabled", True):
            return False
        features = self.data.get("features", {})
        if not isinstance(features, dict):
            return True
        return bool(features.get(name, True))

    def unknown_sections(self) -> list[str]:
        return sorted(set(self.data) - KNOWN_SECTIONS)

    def as_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self.data)


def load_config(path: str | os.PathLike[str] | None = None) -> Config:
    env_path = os.environ.get("KITTY_TOOLS_CONFIG")
    p = Path(path or env_path).expanduser() if (path or env_path) else default_config_path()
    data = copy.deepcopy(DEFAULTS)
    if p.exists():
        try:
            with p.open("rb") as fh:
                raw = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"cannot read {p}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError(f"{p} must contain a TOML table")
        data = _merge(data, raw)
    return Config(data, p)


def write_default(path: Path | None = None, *, force: bool = False) -> Path:
    """Write the configuration shipped with the repository (or a minimal one)."""
    target = path or default_config_path()
    if target.exists() and not force:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    source = repo_root() / "kitty" / "toolkit.toml"
    if source.exists() and source.resolve() != target.resolve():
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        target.write_text(_render_defaults(), encoding="utf-8")
    target.chmod(0o600)
    return target


def _render_defaults() -> str:
    lines = [
        "# kitty-tools configuration.  All keys are optional.",
        "# Generated by kitty-tools install; edit freely.",
        "",
    ]
    for section in ("general", "ssh", "browser", "ports", "images", "sessions", "agent", "extras"):
        lines.append(f"[{section}]")
        for key, value in DEFAULTS[section].items():
            if isinstance(value, bool):
                rendered = "true" if value else "false"
            elif isinstance(value, str):
                rendered = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
            elif isinstance(value, list):
                rendered = "[" + ", ".join('"' + str(v) + '"' if isinstance(v, str) else str(v) for v in value) + "]"
            else:
                rendered = str(value)
            lines.append(f"{key} = {rendered}")
        lines.append("")
    lines.append("[features]")
    lines.append("# name = false   # disable a feature")
    return "\n".join(lines)


def repo_root() -> Path:
    env = os.environ.get("KITTY_TOOLS_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    # .../kitty/kitty_toolkit/config.py -> repo root
    return Path(__file__).resolve().parents[2]
