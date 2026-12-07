import os
import tempfile
import unittest
from unittest import mock

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.features import ssh_persistence
from kitty_toolkit.util import KittyToolsError


def cfg():
    return Config({**DEFAULTS})


class ForwardTests(unittest.TestCase):
    def test_three_and_four_parts(self):
        self.assertEqual(
            ssh_persistence.parse_forward("8080:localhost:80"),
            {"bind": "127.0.0.1", "port": 8080, "target_host": "localhost", "target_port": 80},
        )
        self.assertEqual(
            ssh_persistence.parse_forward("127.0.0.1:8080:db:5432"),
            {"bind": "127.0.0.1", "port": 8080, "target_host": "db", "target_port": 5432},
        )

    def test_rejects_remote_bind_by_default(self):
        with self.assertRaises(KittyToolsError):
            ssh_persistence.parse_forward("0.0.0.0:8080:localhost:80")
        item = ssh_persistence.parse_forward("0.0.0.0:8080:localhost:80", allow_remote_bind=True)
        self.assertEqual(item["bind"], "0.0.0.0")

    def test_rejects_bad_specs(self):
        for spec in ("8080", "8080:localhost", "0:localhost:80", "8080:bad host:80", "8080:localhost:-1"):
            with self.assertRaises(KittyToolsError):
                ssh_persistence.parse_forward(spec)

    def test_forward_arg(self):
        item = ssh_persistence.parse_forward("8080:localhost:80")
        self.assertEqual(ssh_persistence.forward_arg(item), "127.0.0.1:8080:localhost:80")


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_add_dedupe_remove(self):
        item = ssh_persistence.parse_forward("2222:localhost:22")
        self.assertTrue(ssh_persistence.add_forward("server", item))
        self.assertFalse(ssh_persistence.add_forward("server", item))
        state = ssh_persistence.load_state()
        self.assertEqual(len(state["hosts"]["server"]["forwards"]), 1)
        self.assertTrue(ssh_persistence.remove_forward("server", "127.0.0.1:2222:localhost:22"))
        self.assertFalse(ssh_persistence.remove_forward("server", "127.0.0.1:2222:localhost:22"))

    def test_state_file_private(self):
        ssh_persistence.add_forward("server", ssh_persistence.parse_forward("2222:localhost:22"))
        path = ssh_persistence.state_path(ssh_persistence.STATE_NAME)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)


class ConnectionTests(unittest.TestCase):
    def test_argv_has_control_and_forward(self):
        item = ssh_persistence.parse_forward("8080:localhost:80")
        with mock.patch.object(ssh_persistence, "which", return_value=None):
            argv = ssh_persistence.connection_argv("server", cfg(), [item], ["-p", "2222"])
        self.assertEqual(argv[0], "ssh")
        self.assertIn("ControlMaster=auto", argv)
        self.assertIn("127.0.0.1:8080:localhost:80", " ".join(argv))
        self.assertIn("-L", argv)
        self.assertEqual(argv[-2:], ["--", "server"])
        self.assertLess(argv.index("-p"), argv.index("--"))
        self.assertEqual(argv[argv.index("-p") + 1], "2222")

    def test_agent_status_no_socket(self):
        with mock.patch.dict(os.environ, {"SSH_AUTH_SOCK": "/nonexistent/socket"}, clear=False):
            status = ssh_persistence.agent_status(cfg())
        self.assertFalse(status["current_live"])


if __name__ == "__main__":
    unittest.main()
