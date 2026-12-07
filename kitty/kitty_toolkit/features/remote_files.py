"""Remote files: edit, push, pull and paste clipboard images over SSH.

kitty already ships the native ``remote_file`` and ``transfer`` kittens for
shell-integration sessions (`kitten ssh`).  These commands cover the explicit
case (``kitty-tools remote edit host:/path``) and the clipboard-image workflow
without depending on shell integration.

Safety:
* hosts/paths are validated before use;
* uploads write a temporary remote file and rename it into place;
* a failed editor or transfer keeps the local copy and prints its path.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..config import Config, runtime_dir
from ..util import (
    KittyToolsError,
    atomic_write_text,
    confirm,
    info,
    scp_argv,
    ssh_argv,
    validate_host,
    validate_remote_path,
    which,
)

DEFAULT_EDITOR = "nvim"


def parse_remote_spec(spec: str) -> tuple[str, str]:
    if ":" not in spec:
        raise KittyToolsError("expected HOST:PATH (for example server:/etc/hosts)")
    host, path = spec.split(":", 1)
    return validate_host(host), validate_remote_path(path)


def editor_argv(editor: str | None, path: Path) -> list[str]:
    raw = editor or os.environ.get("VISUAL") or os.environ.get("EDITOR") or DEFAULT_EDITOR
    try:
        argv = shlex.split(raw)
    except ValueError as exc:
        raise KittyToolsError(f"invalid editor command: {raw!r}") from exc
    if not argv:
        raise KittyToolsError("empty editor command")
    if not which(argv[0]):
        # EDITOR may be a path; still allow it when it exists.
        if not Path(argv[0]).exists():
            raise KittyToolsError(f"editor not found: {argv[0]}")
    return [*argv, str(path)]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _binary(cmd: list[str], *, stdin_path: Path | None = None, stdout_path: Path | None = None, timeout: float = 120) -> None:
    stdin = open(stdin_path, "rb") if stdin_path else subprocess.DEVNULL
    stdout = open(stdout_path, "wb") if stdout_path else subprocess.DEVNULL
    try:
        proc = subprocess.run(cmd, stdin=stdin, stdout=stdout, stderr=subprocess.PIPE, timeout=timeout)
    except FileNotFoundError as exc:
        raise KittyToolsError(f"executable not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise KittyToolsError(f"transfer timed out after {timeout}s") from exc
    finally:
        if stdin_path:
            stdin.close()
        if stdout_path:
            stdout.close()
    if proc.returncode != 0:
        detail = (proc.stderr or b"").decode("utf-8", "replace").strip()
        raise KittyToolsError(f"ssh transfer failed ({proc.returncode}): {detail[:500]}")


def remote_path_expr(path: str) -> str:
    """A shell expression for a validated remote path.

    ``~`` is expanded by the remote shell's $HOME, not by the local shell.  The
    result is embedded in a single ``sh -c`` script, which ssh quotes as a whole.
    """
    validate_remote_path(path)
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        rest = path[2:]
        return '"$HOME"/' + shlex.quote(rest) if rest else '"$HOME"'
    return shlex.quote(path)


def download(host: str, remote_path: str, local: Path, config: Config) -> None:
    local.parent.mkdir(parents=True, exist_ok=True)
    argv = ssh_argv(host, ["sh", "-c", f"cat -- {remote_path_expr(remote_path)}"], config)
    _binary(argv, stdout_path=local)
    local.chmod(0o600)


def upload(host: str, remote_path: str, local: Path, config: Config) -> None:
    """Atomically replace remote_path via a sibling temporary file."""
    tmp = f"{remote_path}.kitty-tools.tmp.{os.getpid()}"
    script = (
        f"cat > {remote_path_expr(tmp)} && "
        f"mv -f -- {remote_path_expr(tmp)} {remote_path_expr(remote_path)}"
    )
    argv = ssh_argv(host, ["sh", "-c", script], config)
    _binary(argv, stdin_path=local)


def default_remote_path(host: str) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"~/Pictures/kitty-paste-{stamp}.png"


def _ensure_remote_dir(host: str, remote_path: str, config: Config) -> None:
    directory = str(Path(remote_path).parent)
    if directory in ("", "."):
        return
    argv = ssh_argv(host, ["sh", "-c", f"mkdir -p -- {remote_path_expr(directory)}"], config)
    proc = subprocess.run(argv, text=True, capture_output=True, timeout=30)
    if proc.returncode != 0:
        raise KittyToolsError(f"cannot create remote directory {directory}: {proc.stderr.strip()}")


def cmd_edit(args: argparse.Namespace, config: Config) -> int:
    host, remote_path = parse_remote_spec(args.spec)
    work = Path(tempfile.mkdtemp(prefix="edit-", dir=runtime_dir()))
    local = work / (Path(remote_path).name or "remote-file")
    try:
        info(f"downloading {host}:{remote_path}")
        download(host, remote_path, local, config)
        before = _sha256(local)
        argv = editor_argv(args.editor, local)
        if args.new_window:
            argv = ["kitten", "@", "launch", "--type=os-window", "--wait-for-child-to-exit", "--", *argv]
        proc = subprocess.run(argv)
        if proc.returncode != 0 and not args.force:
            info(f"editor exited {proc.returncode}; local copy kept at {local}")
            return proc.returncode or 1
        after = _sha256(local)
        if before == after and not args.force:
            info("no changes; remote file left untouched")
            return 0
        if not args.no_sync:
            info(f"uploading {host}:{remote_path}")
            upload(host, remote_path, local, config)
            info("remote file updated")
        else:
            info(f"local copy: {local}")
        return 0
    except BaseException:
        # Keep the edited copy for recovery; never delete user work silently.
        if local.exists():
            print(f"kitty-tools: local copy kept at {local}", file=sys.stderr)
        raise
    finally:
        # Remove the wrapper directory only when it is empty (i.e. no recovery copy).
        try:
            work.rmdir()
        except OSError:
            pass


def cmd_pull(args: argparse.Namespace, config: Config) -> int:
    host, remote_path = parse_remote_spec(args.spec)
    local = Path(args.local).expanduser()
    if local.exists() and not args.force:
        raise KittyToolsError(f"{local} exists; pass --force to overwrite")
    download(host, remote_path, local, config)
    info(f"saved {local}")
    return 0


def cmd_push(args: argparse.Namespace, config: Config) -> int:
    local = Path(args.local).expanduser()
    if not local.is_file():
        raise KittyToolsError(f"not a regular file: {local}")
    host, remote_path = parse_remote_spec(args.spec)
    if args.ask and not confirm(f"Upload {local} to {host}:{remote_path}?", assume_yes=False):
        return 1
    upload(host, remote_path, local, config)
    info(f"uploaded {host}:{remote_path}")
    return 0


def cmd_paste_image(args: argparse.Namespace, config: Config) -> int:
    host = validate_host(args.host)
    remote_path = validate_remote_path(args.remote_path or default_remote_path(host))
    work = Path(tempfile.mkdtemp(prefix="paste-", dir=runtime_dir()))
    image = work / "clipboard.png"
    try:
        if not which("kitten"):
            raise KittyToolsError("kitten is required to read the clipboard")
        # Native kitty clipboard kitten: asks for permission once, writes a PNG.
        proc = subprocess.run(["kitten", "clipboard", "-g", str(image)], text=True, capture_output=True, timeout=30)
        if proc.returncode != 0 or not image.exists() or image.stat().st_size == 0:
            raise KittyToolsError("clipboard does not contain an image (or permission was denied)")
        _ensure_remote_dir(host, remote_path, config)
        upload(host, remote_path, image, config)
        info(f"pasted image to {host}:{remote_path}")
        print(f"{host}:{remote_path}")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_transfer(args: argparse.Namespace, config: Config) -> int:
    """Use kitty's native transfer kitten when available, else scp."""
    if which("kitten"):
        argv = ["kitten", "transfer", *args.args]
        proc = subprocess.run(argv)
        return proc.returncode
    if len(args.args) != 2:
        raise KittyToolsError("kitten is unavailable; transfer needs exactly SOURCE DEST for scp fallback")
    proc = subprocess.run(scp_argv(args.args[0], args.args[1]))
    return proc.returncode


def add_arguments(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="remote_command", required=True)

    p = sub.add_parser("edit", help="edit a remote file with the local editor and sync changes back")
    p.add_argument("spec", help="HOST:/path/to/file")
    p.add_argument("--editor", help="editor command (default: $VISUAL/$EDITOR/nvim)")
    p.add_argument("--new-window", action="store_true", help="open the editor in a new kitty OS window")
    p.add_argument("--no-sync", action="store_true", help="download only; keep the local copy")
    p.add_argument("--force", action="store_true", help="upload even if the editor exits non-zero or nothing changed")
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser("pull", help="download a remote file")
    p.add_argument("spec", help="HOST:/path/to/file")
    p.add_argument("local", help="local destination")
    p.add_argument("--force", action="store_true", help="overwrite an existing local file")
    p.set_defaults(func=cmd_pull)

    p = sub.add_parser("push", help="upload a local file")
    p.add_argument("local", help="local file")
    p.add_argument("spec", help="HOST:/path/to/file")
    p.add_argument("--ask", action="store_true", help="confirm before uploading")
    p.set_defaults(func=cmd_push)

    p = sub.add_parser("paste-image", help="paste a clipboard image to a remote host")
    p.add_argument("host")
    p.add_argument("remote_path", nargs="?", help="remote destination (default: ~/Pictures/kitty-paste-TIMESTAMP.png)")
    p.set_defaults(func=cmd_paste_image)

    p = sub.add_parser("transfer", help="delegate to kitty's native transfer kitten")
    p.add_argument("args", nargs=argparse.REMAINDER, help="arguments passed to `kitten transfer`")
    p.set_defaults(func=cmd_transfer)


def run(args: argparse.Namespace, config: Config) -> int:
    return int(args.func(args, config) or 0)
