import argparse
import unittest
from unittest import mock

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.features import extras
from kitty_toolkit.util import KittyToolsError


def cfg():
    return Config({**DEFAULTS})


class ClipboardTests(unittest.TestCase):
    def test_copy_argv_stdin_and_file(self):
        self.assertEqual(
            extras.clipboard_argv(target="/dev/stdin"),
            ["kitten", "clipboard", "--wait-for-completion", "/dev/stdin"],
        )
        self.assertEqual(
            extras.clipboard_argv(primary=True, target="/tmp/a.png"),
            ["kitten", "clipboard", "--wait-for-completion", "--use-primary", "/tmp/a.png"],
        )

    def test_paste_argv(self):
        self.assertEqual(
            extras.clipboard_argv(get=True, target="out.png"),
            ["kitten", "clipboard", "--get-clipboard", "out.png"],
        )

    def test_copy_requires_input(self):
        args = argparse.Namespace(files=[], primary=False)
        with mock.patch.object(extras.sys.stdin, "isatty", return_value=True):
            with self.assertRaises(KittyToolsError):
                extras.cmd_copy(args, cfg())


class BroadcastTests(unittest.TestCase):
    def test_rejects_escapes_and_controls(self):
        for text in ("rm -rf /\\n", "a\x1b[31m", "tab\there"):
            with self.assertRaises(KittyToolsError):
                extras.validate_broadcast_text(text)

    def test_accepts_plain_text(self):
        self.assertEqual(extras.validate_broadcast_text("make test"), "make test")

    def test_broadcast_sends_text_and_enter(self):
        calls = []

        def fake_remote(argv, **kwargs):
            calls.append(argv)
            return mock.Mock(returncode=0, stdout="")

        args = argparse.Namespace(text=["make", "test"], match="id:7", no_enter=False, yes=True)
        with mock.patch.object(extras, "kitty_remote", side_effect=fake_remote):
            with mock.patch.object(extras, "_match_count", return_value=1):
                self.assertEqual(extras.cmd_broadcast(args, cfg()), 0)
        self.assertEqual(calls[0], ["send-text", "--match", "id:7", "make test"])
        self.assertEqual(calls[1], ["send-text", "--match", "id:7", "\\r"])

    def test_broadcast_no_enter(self):
        calls = []
        args = argparse.Namespace(text=["echo hi"], match=None, no_enter=True, yes=True)
        with mock.patch.object(extras, "kitty_remote", side_effect=lambda argv, **kw: calls.append(argv) or mock.Mock()):
            with mock.patch.object(extras, "_match_count", return_value=2):
                self.assertEqual(extras.cmd_broadcast(args, cfg()), 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2], "all")


class ThemeTests(unittest.TestCase):
    def test_valid_names(self):
        for name in ("Tokyo Night", "Dracula", "Catppuccin-Mocha"):
            self.assertEqual(extras.validate_theme(name), name)

    def test_invalid_names(self):
        for name in ("", "-bad", "a/b", "a\x00b", "x" * 81):
            with self.assertRaises(KittyToolsError):
                extras.validate_theme(name)

    def test_theme_argv_uses_themes_conf(self):
        captured = []
        args = argparse.Namespace(name="Dracula", dump=False)
        with mock.patch.object(extras, "_require_kitten", return_value="/usr/bin/kitten"):
            with mock.patch.object(extras.subprocess, "run", side_effect=lambda argv: captured.append(argv) or mock.Mock(returncode=0)):
                self.assertEqual(extras.cmd_theme(args, cfg()), 0)
        argv = captured[0]
        self.assertIn("--config-file-name", argv)
        self.assertIn("themes.conf", argv)
        self.assertEqual(argv[-1], "Dracula")
        self.assertIn("all", argv)


if __name__ == "__main__":
    unittest.main()
