"""Open remote URLs in the local browser, with OAuth callback forwarding.

Architecture
------------
``browser connect HOST`` starts a private Unix-socket bridge on the local
machine and requests an SSH *remote* Unix-socket forward to it.  The remote
``browser open`` writes a small JSON request (URL + random token) to that
socket; the bridge validates the token, optionally adds a local port forward to
the existing SSH control master, and opens the URL locally.

Only Unix sockets are used.  Nothing listens on a network interface.  The
remote socket lives in /tmp but every request must carry a token stored in a
0600 file on the remote host, so other users on that host cannot drive the
bridge even if they can connect to the socket.
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
import shlex
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from ..config import Config, runtime_dir
from ..util import (
    KittyToolsError,
    info,
    run as run_cmd,
    ssh_options,
    validate_host,
    which,
)

DEFAULT_REMOTE_SOCKET = "/tmp/kitty-tools-browser.sock"
TOKEN_NAME = "browser.token"
MAX_REQUEST = 65536


# ---------------------------------------------------------------------------
# URL handling
# ---------------------------------------------------------------------------

def validate_url(url: str, allowed_schemes: list[str] | None = None) -> str:
    parts = urlsplit(url)
    schemes = allowed_schemes or ["http", "https"]
    if parts.scheme.lower() not in {s.lower() for s in schemes}:
        raise KittyToolsError(f"refusing URL scheme {parts.scheme!r}; allowed: {', '.join(schemes)}")
    if not parts.netloc:
        raise KittyToolsError(f"URL has no host: {url!r}")
    if parts.username or parts.password:
        raise KittyToolsError("refusing URL with embedded credentials")
    if any(ch in url for ch in "\r\n\x00") or any(ch.isspace() for ch in url):
        raise KittyToolsError("refusing URL with whitespace or control characters")
    return url


def callback_target(url: str) -> tuple[str, int | None]:
    """Return (open_url, port_to_forward).

    Loopback/0.0.0.0 URLs are rewritten to localhost and need a local forward,
    because the browser runs on the local machine while the listener runs on
    the remote one.
    """
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError as exc:
        raise KittyToolsError(f"invalid port in URL: {url!r}") from exc
    host = (parts.hostname or "").lower()
    loopback = host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
    if loopback and port:
        netloc = f"localhost:{port}"
        if parts.username or parts.password:
            raise KittyToolsError("refusing URL with embedded credentials")
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment)), port
    return url, None


def port_valid(port: int) -> bool:
    return 1024 <= int(port) <= 65535


# ---------------------------------------------------------------------------
# Request/response helpers
# ---------------------------------------------------------------------------

def encode_request(payload: dict) -> bytes:
    return (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")


def decode_request(raw: bytes) -> dict:
    if len(raw) > MAX_REQUEST:
        raise KittyToolsError("request too large")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KittyToolsError("invalid JSON request") from exc
    if not isinstance(payload, dict):
        raise KittyToolsError("request must be a JSON object")
    return payload


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------

class BrowserBridge:
    def __init__(self, config: Config, *, socket_path: Path, token: str, host: str | None = None):
        self.config = config
        self.socket_path = socket_path
        self.token = token
        self.host = host
        self.stop = False
        self.sock: socket.socket | None = None

    def _forward(self, port: int) -> None:
        if not self.host:
            raise KittyToolsError("no SSH host configured for this bridge; start it with --host")
        if not port_valid(port):
            raise KittyToolsError(f"port {port} is outside the allowed range (1024-65535)")
        argv = [
            "ssh",
            *ssh_options(self.config),
            "-O", "forward",
            "-L", f"127.0.0.1:{port}:localhost:{port}",
            "--", self.host,
        ]
        proc = run_cmd(argv, timeout=15)
        if proc.returncode != 0:
            raise KittyToolsError(f"ssh forward failed: {(proc.stderr or '').strip()[:300]}")

    def _open(self, url: str) -> None:
        opener = self.config.get("browser.open_command", "")
        if opener:
            argv = [*shlex.split(opener), url]
        elif which("xdg-open"):
            argv = ["xdg-open", url]
        else:
            raise KittyToolsError("no opener available (install xdg-open or set browser.open_command)")
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def handle(self, payload: dict) -> dict:
        action = payload.get("action")
        if action == "ping":
            return {"ok": True, "host": self.host, "pid": os.getpid()}
        token = payload.get("token")
        if not isinstance(token, str) or not hmac.compare_digest(token, self.token):
            return {"ok": False, "error": "unauthorized"}
        if action == "open":
            url = payload.get("url")
            if not isinstance(url, str):
                return {"ok": False, "error": "missing url"}
            allowed = self.config.get("browser.allowed_schemes", ["http", "https"])
            url = validate_url(url, allowed)
            open_url, port = callback_target(url)
            if port is not None:
                self._forward(port)
            self._open(open_url)
            return {"ok": True, "opened": open_url, "forwarded": port}
        if action == "forward":
            port = payload.get("port")
            if not isinstance(port, int):
                return {"ok": False, "error": "missing port"}
            if not port_valid(port):
                return {"ok": False, "error": "port must be between 1024 and 65535"}
            self._forward(port)
            return {"ok": True, "forwarded": port}
        return {"ok": False, "error": f"unknown action: {action!r}"}

    def serve_forever(self) -> int:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.socket_path.parent.chmod(0o700)
        except OSError:
            pass
        if self.socket_path.exists():
            self.socket_path.unlink()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o600)
        sock.listen(16)
        sock.settimeout(0.5)
        self.sock = sock

        def _stop(_signum, _frame):
            self.stop = True

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        try:
            while not self.stop:
                try:
                    conn, _ = sock.accept()
                except socket.timeout:
                    continue
                with conn:
                    conn.settimeout(5)
                    try:
                        raw = conn.recv(MAX_REQUEST)
                        payload = decode_request(raw)
                        response = self.handle(payload)
                    except (KittyToolsError, OSError) as exc:
                        response = {"ok": False, "error": str(exc)}
                    try:
                        conn.sendall(encode_request(response))
                    except OSError:
                        pass
        finally:
            sock.close()
            try:
                self.socket_path.unlink()
            except OSError:
                pass
        return 0


def bridge_request(socket_path: str, payload: dict, timeout: float = 5) -> dict:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(socket_path)
        sock.sendall(encode_request(payload))
        raw = sock.recv(MAX_REQUEST)
    except (FileNotFoundError, ConnectionRefusedError, socket.timeout) as exc:
        raise KittyToolsError(f"browser bridge is not running at {socket_path}") from exc
    finally:
        sock.close()
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KittyToolsError("browser bridge returned an invalid response") from exc


# ---------------------------------------------------------------------------
# Remote side
# ---------------------------------------------------------------------------

def token_file() -> Path:
    raw = os.environ.get("KITTY_TOOLS_BROWSER_TOKEN_FILE")
    return Path(raw).expanduser() if raw else Path.home() / ".config" / "kitty" / TOKEN_NAME


def remote_socket() -> str:
    return os.environ.get("KITTY_TOOLS_BROWSER_SOCK", DEFAULT_REMOTE_SOCKET)


def read_token() -> str:
    path = token_file()
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise KittyToolsError(f"cannot read bridge token {path}; run `kitty-tools browser connect HOST` locally") from exc
    if not token:
        raise KittyToolsError(f"empty bridge token: {path}")
    return token


def cmd_open(args: argparse.Namespace, config: Config) -> int:
    url = validate_url(args.url, config.get("browser.allowed_schemes", ["http", "https"]))
    sock = args.socket or remote_socket()
    # Outside SSH, there is no need for a bridge.
    if not args.socket and not os.environ.get("SSH_CONNECTION"):
        opener = config.get("browser.open_command", "")
        if opener:
            argv = [*shlex.split(opener), url]
        elif which("xdg-open"):
            argv = ["xdg-open", url]
        else:
            raise KittyToolsError("no opener available (install xdg-open or set browser.open_command)")
        return subprocess.run(argv).returncode
    payload = {"action": "open", "url": url, "token": read_token()}
    response = bridge_request(sock, payload)
    if not response.get("ok"):
        raise KittyToolsError(f"bridge refused request: {response.get('error', 'unknown error')}")
    info(f"opened {response.get('opened', url)} (forwarded port: {response.get('forwarded') or 'none'})")
    return 0


def cmd_callback(args: argparse.Namespace, config: Config) -> int:
    port = int(args.port)
    if not port_valid(port):
        raise KittyToolsError("port must be between 1024 and 65535")
    sock = args.socket or remote_socket()
    url = f"http://localhost:{port}/"
    # `open` forwards loopback URLs itself, so do not forward twice.
    payload = {"action": "open", "url": url, "token": read_token()}
    response = bridge_request(sock, payload)
    if not response.get("ok"):
        raise KittyToolsError(f"bridge refused open: {response.get('error', 'unknown error')}")
    info(f"opened {url} with a local forward to the remote listener")
    return 0


def cmd_status(args: argparse.Namespace, config: Config) -> int:
    sock = args.socket or remote_socket()
    response = bridge_request(sock, {"action": "ping"})
    print(json.dumps(response, indent=2))
    return 0 if response.get("ok") else 1


# ---------------------------------------------------------------------------
# Local connection helper
# ---------------------------------------------------------------------------

def local_socket(config: Config) -> Path:
    raw = config.get("browser.socket", "")
    return Path(raw).expanduser() if raw else runtime_dir() / "browser.sock"


def _write_remote_token(host: str, token: str, config: Config) -> None:
    script = (
        'umask 077; mkdir -p -- "$HOME/.config/kitty"; '
        f'cat > "$HOME/.config/kitty/{TOKEN_NAME}"'
    )
    proc = run_cmd(
        ["ssh", *ssh_options(config, batch=False), "--", host, script],
        input_text=token + "\n",
        timeout=60,
    )
    if proc.returncode != 0:
        raise KittyToolsError(f"cannot install remote bridge token: {(proc.stderr or '').strip()[:300]}")


def _remove_remote_token(host: str, config: Config) -> None:
    script = f'rm -f -- "$HOME/.config/kitty/{TOKEN_NAME}"'
    try:
        run_cmd(["ssh", *ssh_options(config), "--", host, script], timeout=15)
    except KittyToolsError:
        pass


def connect_argv(host: str, sock_path: Path, config: Config, ssh_args: list[str]) -> list[str]:
    """Build the SSH argv that shares the control master and forwards the socket."""
    ssh_cmd = ["kitten", "ssh"] if which("kitten") else ["ssh"]
    return [
        *ssh_cmd,
        *ssh_options(config, batch=False),
        "-R", f"{DEFAULT_REMOTE_SOCKET}:{sock_path}",
        "-o", "StreamLocalBindUnlink=yes",
        "--", host, *ssh_args,
    ]


def cmd_connect(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    sock_path = local_socket(config)
    if sock_path.exists():
        response = None
        try:
            response = bridge_request(str(sock_path), {"action": "ping"}, timeout=1)
        except KittyToolsError:
            response = None
        if response and response.get("ok"):
            raise KittyToolsError(f"a browser bridge is already running at {sock_path} (host {response.get('host')})")
        try:
            sock_path.unlink()
        except OSError:
            pass

    token = secrets.token_urlsafe(32)
    _write_remote_token(host, token, config)
    log = runtime_dir() / "browser-bridge.log"
    env = dict(os.environ)
    env["KITTY_TOOLS_BRIDGE_TOKEN"] = token
    env.setdefault("KITTY_TOOLS_ROOT", str(Path(__file__).resolve().parents[3]))
    env.setdefault("PYTHONPATH", str(Path(__file__).resolve().parents[2]))
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "kitty_toolkit.cli", "browser", "bridge",
            "--socket", str(sock_path), "--host", host,
        ],
        stdin=subprocess.DEVNULL,
        stdout=open(log, "ab"),
        stderr=subprocess.STDOUT,
        start_new_session=True,
        env=env,
    )
    try:
        deadline = time.time() + 5
        while time.time() < deadline:
            if sock_path.exists():
                break
            if proc.poll() is not None:
                detail = log.read_text(encoding="utf-8", errors="replace")[-1000:] if log.exists() else ""
                raise KittyToolsError(f"browser bridge failed to start: {detail}")
            time.sleep(0.05)
        else:
            raise KittyToolsError("browser bridge did not create its socket in time")

        argv = connect_argv(host, sock_path, config, args.ssh_args)
        info(f"browser bridge ready; opening URLs from {host} locally")
        return subprocess.run(argv).returncode
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        try:
            sock_path.unlink()
        except OSError:
            pass
        if not args.no_cleanup:
            _remove_remote_token(host, config)


def cmd_bridge(args: argparse.Namespace, config: Config) -> int:
    token = args.token or os.environ.get("KITTY_TOOLS_BRIDGE_TOKEN")
    if not token:
        raise KittyToolsError("bridge token is missing (set KITTY_TOOLS_BRIDGE_TOKEN)")
    sock_path = Path(args.socket).expanduser() if args.socket else local_socket(config)
    bridge = BrowserBridge(config, socket_path=sock_path, token=token, host=args.host)
    return bridge.serve_forever()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="browser_command", required=True)

    p = sub.add_parser("connect", help="start an SSH session with the browser bridge forwarded")
    p.add_argument("host")
    p.add_argument("--no-cleanup", action="store_true", help="keep the remote token after the session")
    p.add_argument("ssh_args", nargs=argparse.REMAINDER, help="extra ssh args (use -- before them)")
    p.set_defaults(func=cmd_connect)

    p = sub.add_parser("bridge", help="run the local bridge (normally started by `connect`)")
    p.add_argument("--socket", help="local socket path")
    p.add_argument("--host", help="SSH host used for callback forwards")
    p.add_argument("--token", help="shared token (prefer KITTY_TOOLS_BRIDGE_TOKEN)")
    p.set_defaults(func=cmd_bridge)

    p = sub.add_parser("open", help="open a URL in the local browser")
    p.add_argument("url")
    p.add_argument("--socket", help="remote bridge socket")
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("callback", help="forward a remote localhost port and open it locally")
    p.add_argument("port", type=int)
    p.add_argument("--socket", help="remote bridge socket")
    p.set_defaults(func=cmd_callback)

    p = sub.add_parser("status", help="check whether the bridge is alive")
    p.add_argument("--socket", help="remote bridge socket")
    p.set_defaults(func=cmd_status)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
