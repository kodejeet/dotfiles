import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.features import session_persistence
from kitty_toolkit.util import KittyToolsError


def cfg():
    return Config({**DEFAULTS})


class NameTests(unittest.TestCase):
    def test_valid(self):
        for name in ("dev", "auto-20261207", "a.b_c-1"):
            self.assertEqual(session_persistence.validate_name(name), name)

    def test_invalid(self):
        for name in ("", "-bad", "../x", "a/b", "a b", "x" * 65):
            with self.assertRaises(KittyToolsError):
                session_persistence.validate_name(name)


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_save_defaults_to_state_not_tracked(self):
        config = cfg()
        state = session_persistence.save_dir(config)
        self.assertIn(self.tmp.name, str(state))
        tracked = session_persistence.save_dir(config, tracked=True)
        self.assertNotIn(self.tmp.name, str(tracked))

    def test_search_and_resolve(self):
        config = cfg()
        directory = session_persistence.save_dir(config)
        directory.mkdir(parents=True)
        path = directory / "dev.kitty-session"
        path.write_text("new_tab\n", encoding="utf-8")
        self.assertEqual(session_persistence.resolve_session("dev", config), path)
        self.assertEqual(session_persistence.list_sessions(config)[0]["name"], "dev")
        with self.assertRaises(KittyToolsError):
            session_persistence.resolve_session("missing", config)

    def test_build_save_argv(self):
        argv = session_persistence.build_save_argv(Path("/tmp/s"), "dev")
        self.assertEqual(argv[:5], ["kitten", "@", "action", "save_as_session", "--save-only"])
        self.assertIn("/tmp/s", argv)
        self.assertEqual(argv[-1], "dev")


class TmuxTests(unittest.TestCase):
    def test_parse_sessions(self):
        output = "work\t/home/kode/work\t2\nscratch\t/home/kode\t1\nbad name\t/x\t1\n"
        with mock.patch.object(session_persistence, "which", return_value="/usr/bin/tmux"):
            with mock.patch.object(session_persistence, "run_cmd") as run:
                run.return_value = mock.Mock(returncode=0, stdout=output)
                sessions = session_persistence.tmux_sessions()
        self.assertEqual([s["name"] for s in sessions], ["work", "scratch"])
        self.assertEqual(sessions[0]["windows"], 2)

    def test_no_tmux(self):
        with mock.patch.object(session_persistence, "which", return_value=None):
            self.assertEqual(session_persistence.tmux_sessions(), [])


if __name__ == "__main__":
    unittest.main()
