"""Display local and remote images with kitty's graphics protocol.

All rendering is delegated to the native `kitten icat`; this module only
fetches bytes safely (SSH or HTTPS), enforces a size limit, and builds argv.
"""

from __future__ import annotations

import argparse
import shlex
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..config import Config, runtime_dir
from ..util import (
    KittyToolsError,
    run as run_cmd,
    ssh_argv,
    validate_host,
    validate_remote_path,
    which,
)


def parse_image_spec(spec: str) -> tuple[str | None, str]:
    if ":" in spec and not spec.startswith(("/", "./", "../")):
        host, path = spec.split(":", 1)
        # A Windows drive letter or a local path with a colon is not an SSH host.
        if host and "/" not in host and "\\" not in host:
            return validate_host(host), validate_remote_path(path)
    return None, spec


def remote_path_expr(path: str) -> str:
    validate_remote_path(path)
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        rest = path[2:]
        return '"$HOME"/' + shlex.quote(rest) if rest else '"$HOME"'
    return shlex.quote(path)


def validate_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise KittyToolsError("only http/https image URLs are allowed")
    if not parts.netloc or parts.username or parts.password:
        raise KittyToolsError("invalid image URL")
    if any(ch.isspace() or ch in "\r\n\x00" for ch in url):
        raise KittyToolsError("invalid image URL")
    return url


def icat_argv(image: str | Path, args: argparse.Namespace, *, remote: bool = False) -> list[str]:
    argv = ["kitten", "icat"]
    if args.align:
        argv += ["--align", args.align]
    if args.width and args.height:
        argv += ["--place", f"{args.width}x{args.height}@0x0"]
    elif args.width:
        argv += ["--fit", "width"]
    elif args.height:
        argv += ["--fit", "height"]
    if args.scale_up:
        argv += ["--scale-up"]
    mode = args.transfer_mode or ("stream" if remote else "detect")
    argv += ["--transfer-mode", mode, str(image)]
    return argv


def _download_ssh(host: str, remote_path: str, destination: Path, config: Config, limit: int) -> None:
    argv = ssh_argv(host, ["sh", "-c", f"cat -- {remote_path_expr(remote_path)}"], config)
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None
    written = 0
    try:
        with destination.open("wb") as fh:
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                written += len(chunk)
                if written > limit:
                    proc.kill()
                    raise KittyToolsError(f"remote image exceeds {limit} bytes")
                fh.write(chunk)
        stderr = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", "replace")
        if proc.wait() != 0:
            raise KittyToolsError(f"cannot read {host}:{remote_path}: {stderr.strip()[:300]}")
    finally:
        if proc.poll() is None:
            proc.kill()
        destination.chmod(0o600)


def _download_url(url: str, destination: Path, limit: int) -> None:
    url = validate_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "kitty-tools-image/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            length = response.headers.get("Content-Length")
            try:
                announced = int(length) if length else 0
            except ValueError:
                announced = 0
            if announced > limit:
                raise KittyToolsError(f"image exceeds {limit} bytes")
            written = 0
            with destination.open("wb") as fh:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > limit:
                        raise KittyToolsError(f"image exceeds {limit} bytes")
                    fh.write(chunk)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise KittyToolsError(f"cannot download image: {exc}") from exc
    finally:
        if destination.exists():
            destination.chmod(0o600)


def _display(path: str | Path, args: argparse.Namespace, *, remote: bool = False) -> int:
    if not which("kitten"):
        raise KittyToolsError("kitten is required for image display")
    return subprocess.run(icat_argv(path, args, remote=remote)).returncode


def cmd_show(args: argparse.Namespace, config: Config) -> int:
    host, path = parse_image_spec(args.target)
    limit = int(config.get("images.max_bytes", 52428800))
    if host is None:
        local = Path(path).expanduser()
        if not local.is_file():
            raise KittyToolsError(f"not a file: {local}")
        if local.stat().st_size > limit:
            raise KittyToolsError(f"image exceeds {limit} bytes")
        return _display(local, args)
    work = Path(tempfile.mkdtemp(prefix="image-", dir=runtime_dir()))
    local = work / (Path(path).name or "image")
    try:
        _download_ssh(host, path, local, config, limit)
        return _display(local, args, remote=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_url(args: argparse.Namespace, config: Config) -> int:
    work = Path(tempfile.mkdtemp(prefix="image-url-", dir=runtime_dir()))
    local = work / "download"
    try:
        _download_url(args.url, local, int(config.get("images.max_bytes", 52428800)))
        return _display(local, args, remote=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_clipboard(args: argparse.Namespace, config: Config) -> int:
    work = Path(tempfile.mkdtemp(prefix="image-clip-", dir=runtime_dir()))
    local = work / "clipboard.png"
    try:
        proc = run_cmd(["kitten", "clipboard", "-g", str(local)], timeout=30)
        if proc.returncode != 0 or not local.exists() or local.stat().st_size == 0:
            raise KittyToolsError("clipboard does not contain an image")
        return _display(local, args, remote=False)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_clear(args: argparse.Namespace, config: Config) -> int:
    return subprocess.run(["kitten", "icat", "--clear-all"]).returncode


def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="image_command", required=True)

    def display_options(p: argparse.ArgumentParser) -> None:
        p.add_argument("--align", choices=["center", "left", "right"])
        p.add_argument("--width", type=int, help="width in cells")
        p.add_argument("--height", type=int, help="height in cells")
        p.add_argument("--scale-up", action="store_true")
        p.add_argument("--transfer-mode", choices=["detect", "stream", "file", "memory"])

    p = sub.add_parser("show", help="display a local file or HOST:/path image")
    p.add_argument("target")
    display_options(p)
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("url", help="display an http(s) image")
    p.add_argument("url")
    display_options(p)
    p.set_defaults(func=cmd_url)

    p = sub.add_parser("clipboard", help="display an image from the clipboard")
    display_options(p)
    p.set_defaults(func=cmd_clipboard)

    p = sub.add_parser("clear", help="remove all displayed images")
    p.set_defaults(func=cmd_clear)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
