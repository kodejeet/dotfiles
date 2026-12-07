import argparse
import os
import tempfile
import unittest
from unittest import mock

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.features import port_discovery


def cfg():
    return Config({**DEFAULTS})


SS_SAMPLE = """\
LISTEN 0      4096       127.0.0.1:631          0.0.0.0:*
LISTEN 0      4096         0.0.0.0:22           0.0.0.0:*
LISTEN 0      4096            [::]:80              [::]:*
LISTEN 0      4096         127.0.0.1:5432         0.0.0.0:*    users:(("postgres",pid=10,fd=5))
"""

NETSTAT_SAMPLE = """\
Active Internet connections (only servers)
Proto Recv-Q Send-Q Local Address           Foreign Address         State
tcp        0      0 0.0.0.0:22              0.0.0.0:*               LISTEN
tcp6       0      0 :::443                  :::*                    LISTEN
"""


class ScanTests(unittest.TestCase):
    def test_parse_ss(self):
        records = port_discovery.parse_ss(SS_SAMPLE)
        self.assertEqual([r["port"] for r in records], [22, 80, 631, 5432])
        self.assertEqual(records[-1]["process"], "postgres")
        self.assertIn("127.0.0.1", records[-1]["addresses"])

    def test_parse_netstat(self):
        records = port_discovery.parse_ss(NETSTAT_SAMPLE)
        self.assertEqual([r["port"] for r in records], [22, 443])

    def test_ignores_noise(self):
        self.assertEqual(port_discovery.parse_ss("header\n\nnot a port\n"), [])


class ForwardTests(unittest.TestCase):
    def test_record_and_arg(self):
        item = port_discovery.forward_record(8080, 80)
        self.assertEqual(item["port"], 8080)
        self.assertEqual(item["target_port"], 80)
        self.assertEqual(port_discovery.forward_arg(item), "127.0.0.1:8080:localhost:80")

    def test_ssh_forward_argv(self):
        captured = []
        with mock.patch.object(port_discovery, "run_cmd", side_effect=lambda argv, **kw: captured.append(argv) or mock.Mock(returncode=0)):
            port_discovery.ssh_forward("server", port_discovery.forward_record(8080, 80), cfg())
        argv = captured[0]
        self.assertEqual(argv[0], "ssh")
        self.assertIn("-O", argv)
        self.assertIn("forward", argv)
        self.assertIn("127.0.0.1:8080:localhost:80", argv)
        self.assertIn("server", argv)


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_save_list_remove_fallback(self):
        item = port_discovery.forward_record(8080, 80)
        self.assertTrue(port_discovery._save_forward("server", item))
        self.assertFalse(port_discovery._save_forward("server", item))
        self.assertEqual(len(port_discovery._saved_forwards("server")), 1)
        self.assertTrue(port_discovery._remove_forward("server", 8080))
        self.assertEqual(port_discovery._saved_forwards("server"), [])

    def test_close_cancels_the_saved_target(self):
        item = port_discovery.forward_record(8081, 80)
        port_discovery._save_forward("server", item)
        captured = []
        with mock.patch.object(
            port_discovery, "ssh_forward",
            side_effect=lambda host, record, config, **kw: captured.append(record),
        ), mock.patch.object(port_discovery, "run_cmd"):
            self.assertEqual(
                port_discovery.cmd_close(argparse.Namespace(host="server", port=8081), cfg()),
                0,
            )
        self.assertEqual(captured[0]["target_port"], 80)
        self.assertEqual(port_discovery._saved_forwards("server"), [])


if __name__ == "__main__":
    unittest.main()
