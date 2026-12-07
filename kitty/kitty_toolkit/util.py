"""Small, dependency-free helpers shared by feature modules.

Security notes:
* every external command is executed as an argv list (never ``shell=True``);
* remote hosts and paths are validated before being handed to ssh/scp;
* state and runtime directories are created with mode 0700 and files 0600.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable, Sequence

from .config import Config, runtime_dir, state_dir


class KittyToolsError(RuntimeError):
    """A user-facing failure, printed without a traceback."""


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

_LEVELS = {"debug": 10, "info": 20, "warn": 30, "error": 40}


def log_level(config: Config | None = None) -> int:
    name = config.get("general.log_level", "info") if config else os.environ.get("KITTY_TOOLS_LOG", "info")
    return _LEVELS.get(str(name).lower(), 20)


def _emit(level: str, message: str, config: Config | None = None) -> None:
    if _LEVELS[level] >= log_level(config):
        stream = sys.stderr if level in ("warn", "error") else sys.stdout
        print(message, file=stream)


def debug(message: str, config: Config | None = None) -> None:
    _emit("debug", message, config)


def info(message: str, config: Config | None = None) -> None:
    _emit("info", message, config)


def warn(message: str, config: Config | None = None) -> None:
    _emit("warn", message, config)


def error(message: str) -> None:
    print(message, file=sys.stderr)


# ---------------------------------------------------------------------------
# Subprocesses
# ---------------------------------------------------------------------------

def which(name: str) -> str | None:
    return shutil.which(name)


def require(name: str) -> str:
    found = which(name)
    if not found:
        raise KittyToolsError(f"required executable not found: {name}")
    return found


def run(
    argv: Sequence[str],
    *,
    timeout: float | None = 30,
    check: bool = False,
    input_text: str | None = None,
    capture: bool = True,
    env: dict[str, str] | None = None,
    cwd: str | os.PathLike[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(
            list(argv),
            input=input_text,
            text=True,
            capture_output=capture,
            timeout=timeout,
            check=False,
            env=env,
            cwd=cwd,
        )
    except FileNotFoundError as exc:
        raise KittyToolsError(f"executable not found: {argv[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise KittyToolsError(f"timed out after {timeout}s: {argv[0]}") from exc
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise KittyToolsError(f"{argv[0]} failed ({proc.returncode}): {detail[:500]}")
    return proc


# ---------------------------------------------------------------------------
# Kitty remote control
# ---------------------------------------------------------------------------

def kitty_socket() -> str | None:
    """Return the remote-control socket for the current kitty window."""
    explicit = os.environ.get("KITTY_TOOLS_SOCKET")
    if explicit:
        return explicit
    listen = os.environ.get("KITTY_LISTEN_ON")
    if listen:
        return listen
    # Fall back to the newest socket in the runtime dir.  This is useful from a
    # detached process that did not inherit KITTY_LISTEN_ON.
    candidates = sorted(runtime_dir().glob("kitty-*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for cand in candidates:
        if cand.is_socket():
            return f"unix:{cand}"
    return None


def kitty_remote(args: Sequence[str], *, timeout: float = 5, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["kitten", "@"]
    sock = kitty_socket()
    if sock:
        cmd += ["--to", sock]
    cmd += list(args)
    return run(cmd, timeout=timeout, check=check)


def kitty_ls(timeout: float = 5) -> dict[str, Any]:
    proc = kitty_remote(["ls"], timeout=timeout)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise KittyToolsError("kitty returned invalid JSON for `kitten @ ls`") from exc
    if not isinstance(data, list):
        raise KittyToolsError("unexpected `kitten @ ls` response")
    # Newer kitty returns a single-element list with an "os-windows" key.
    if len(data) == 1 and isinstance(data[0], dict) and "os-windows" in data[0]:
        return data[0]
    return {"os-windows": data}


def iter_windows(data: dict[str, Any]) -> Iterable[dict[str, Any]]:
    for os_window in data.get("os-windows", []):
        for tab in os_window.get("tabs", []):
            for window in tab.get("windows", []):
                item = dict(window)
                item["_os_window_id"] = os_window.get("id")
                item["_tab_id"] = tab.get("id")
                item["_tab_title"] = tab.get("title")
                yield item


# ---------------------------------------------------------------------------
# SSH helpers and validation
# ---------------------------------------------------------------------------

_HOST_RE = re.compile(r"^(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9._-]+$")


def validate_host(host: str) -> str:
    host = (host or "").strip()
    if not host or host.startswith("-") or not _HOST_RE.match(host):
        raise KittyToolsError(f"invalid ssh host: {host!r}")
    return host


def validate_remote_path(path: str) -> str:
    path = path or ""
    if not path or path.startswith("-") or "\x00" in path or "\n" in path or "\r" in path:
        raise KittyToolsError(f"invalid remote path: {path!r}")
    return path


def control_path(config: Config) -> Path:
    raw = str(config.get("ssh.control_path", "~/.ssh/kitty-tools/%C"))
    path = Path(os.path.expandvars(raw)).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass
    return path


def ssh_options(config: Config, *, batch: bool = True) -> list[str]:
    cp = control_path(config)
    opts = [
        "-o", "ControlMaster=auto",
        "-o", f"ControlPath={cp}",
        "-o", f"ControlPersist={config.get('ssh.control_persist', '10m')}",
        "-o", f"ConnectTimeout={int(config.get('ssh.connect_timeout', 10))}",
        "-o", f"ServerAliveInterval={int(config.get('ssh.server_alive_interval', 30))}",
        "-o", f"ServerAliveCountMax={int(config.get('ssh.server_alive_count_max', 3))}",
    ]
    if batch:
        opts += ["-o", "BatchMode=yes"]
    return opts


def ssh_argv(host: str, remote_argv: Sequence[str], config: Config, *, batch: bool = True) -> list[str]:
    host = validate_host(host)
    return ["ssh", *ssh_options(config, batch=batch), "--", host, shlex.join([str(x) for x in remote_argv])]


def ssh_run(host: str, remote_argv: Sequence[str], config: Config, *, timeout: float = 20, check: bool = False) -> subprocess.CompletedProcess[str]:
    return run(ssh_argv(host, remote_argv, config), timeout=timeout, check=check)


def scp_argv(source: str, destination: str) -> list[str]:
    return ["scp", "--", source, destination]


def remote_spec(host: str, path: str) -> str:
    validate_host(host)
    validate_remote_path(path)
    return f"{host}:{path}"


# ---------------------------------------------------------------------------
# State files
# ---------------------------------------------------------------------------

def atomic_write_text(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any, mode: int = 0o600) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n", mode=mode)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def state_path(name: str) -> Path:
    return state_dir() / name


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

def confirm(prompt: str, *, assume_yes: bool = False) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        raise KittyToolsError("refusing to continue without a TTY; pass --yes for non-interactive use")
    answer = input(f"{prompt} [y/N] ").strip().lower()
    return answer in ("y", "yes")


def parse_kitty_version(text: str) -> tuple[int, int, int] | None:
    match = re.search(r"kitty\s+(\d+)\.(\d+)\.(\d+)", text)
    if not match:
        return None
    return tuple(int(x) for x in match.groups())  # type: ignore[return-value]


def human_bytes(value: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if abs(value) < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GiB"


def human_seconds(value: float) -> str:
    if value < 1:
        return f"{value * 1000:.0f} ms"
    return f"{value:.2f} s"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def table(rows: list[list[str]], headers: list[str]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))
    fmt = "  ".join("{:<%d}" % w for w in widths)
    lines = [fmt.format(*headers), fmt.format(*("-" * w for w in widths))]
    lines.extend(fmt.format(*row) for row in rows)
    return "\n".join(lines)
