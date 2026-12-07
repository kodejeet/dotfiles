import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.features import remote_files
from kitty_toolkit.util import KittyToolsError


def cfg():
    return Config({**DEFAULTS})


class RemoteSpecTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(remote_files.parse_remote_spec("server:/etc/hosts"), ("server", "/etc/hosts"))
        self.assertEqual(remote_files.parse_remote_spec("user@server:dir/file"), ("user@server", "dir/file"))

    def test_parse_rejects(self):
        for spec in ("server", "-oProxyCommand=x:/tmp", "host:", "host:-rf"):
            with self.assertRaises(KittyToolsError):
                remote_files.parse_remote_spec(spec)

    def test_home_expression(self):
        self.assertEqual(remote_files.remote_path_expr("~"), '"$HOME"')
        self.assertEqual(remote_files.remote_path_expr("~/Pictures/a.png"), '"$HOME"/Pictures/a.png')
        self.assertEqual(remote_files.remote_path_expr("~/a b"), '"$HOME"/\'a b\'')
        self.assertEqual(remote_files.remote_path_expr("/tmp/a;b"), "'/tmp/a;b'")


class EditorTests(unittest.TestCase):
    def test_editor_argv_splits(self):
        with mock.patch("kitty_toolkit.features.remote_files.which", return_value="/usr/bin/nvim"):
            argv = remote_files.editor_argv("nvim -u NONE", Path("/tmp/x"))
        self.assertEqual(argv, ["nvim", "-u", "NONE", "/tmp/x"])

    def test_editor_missing(self):
        with mock.patch("kitty_toolkit.features.remote_files.which", return_value=None):
            with self.assertRaises(KittyToolsError):
                remote_files.editor_argv("definitely-missing", Path("/tmp/x"))


class TransferCommandTests(unittest.TestCase):
    def test_download_uses_home_expansion(self):
        calls = []

        def fake_binary(cmd, **kw):
            calls.append(cmd)
            target = kw.get("stdout_path")
            if target:
                Path(target).write_bytes(b"data")

        with mock.patch.object(remote_files, "_binary", side_effect=fake_binary):
            with tempfile.TemporaryDirectory() as tmp:
                remote_files.download("host", "~/a b.png", Path(tmp) / "x", cfg())
        script = calls[0][-1]
        self.assertIn('"$HOME"', script)
        self.assertIn("a b.png", script)
        self.assertNotIn("'~/", script)

    def test_upload_is_atomic_and_quotes(self):
        calls = []
        with mock.patch.object(remote_files, "_binary", side_effect=lambda cmd, **kw: calls.append(cmd)):
            with tempfile.TemporaryDirectory() as tmp:
                local = Path(tmp) / "x"
                local.write_text("x")
                remote_files.upload("host", "/tmp/a b", local, cfg())
        script = calls[0][-1]
        self.assertIn("cat >", script)
        self.assertIn("mv -f --", script)
        self.assertIn("kitty-tools.tmp", script)
        self.assertIn("a b", script)


if __name__ == "__main__":
    unittest.main()
