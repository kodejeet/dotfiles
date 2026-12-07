import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.util import (
    KittyToolsError,
    atomic_write_json,
    parse_kitty_version,
    read_json,
    ssh_argv,
    validate_host,
    validate_remote_path,
)


def cfg():
    return Config({**DEFAULTS})


class ValidationTests(unittest.TestCase):
    def test_valid_hosts(self):
        for host in ("server", "user@server", "host.example.com", "host-1"):
            self.assertEqual(validate_host(host), host)

    def test_rejects_injection_and_option_hosts(self):
        for host in ("-oProxyCommand=sh", "host name", "host;rm", "user@host/../x", "", "a\nb"):
            with self.assertRaises(KittyToolsError):
                validate_host(host)

    def test_remote_paths(self):
        self.assertEqual(validate_remote_path("/etc/hosts"), "/etc/hosts")
        self.assertEqual(validate_remote_path("dir/file with space"), "dir/file with space")
        for path in ("", "-rf", "a\nb", "a\x00b"):
            with self.assertRaises(KittyToolsError):
                validate_remote_path(path)

    def test_ssh_argv_quotes_remote_command(self):
        argv = ssh_argv("user@host", ["cat", "--", "/tmp/a b; rm -rf /"], cfg())
        self.assertEqual(argv[0], "ssh")
        self.assertIn("--", argv)
        self.assertTrue(argv[-1].endswith("'/tmp/a b; rm -rf /'"))

    def test_version_parse(self):
        self.assertEqual(parse_kitty_version("kitty 0.45.0 created by Kovid Goyal"), (0, 45, 0))
        self.assertIsNone(parse_kitty_version("nonsense"))


class StateTests(unittest.TestCase):
    def test_atomic_json_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            atomic_write_json(path, {"a": 1})
            self.assertEqual(read_json(path), {"a": 1})
            mode = stat.S_IMODE(os.stat(path).st_mode)
            self.assertEqual(mode, 0o600)

    def test_read_json_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(read_json(Path(tmp) / "missing.json", {"x": 1}), {"x": 1})
            bad = Path(tmp) / "bad.json"
            bad.write_text("nope")
            self.assertEqual(read_json(bad, []), [])


if __name__ == "__main__":
    unittest.main()
