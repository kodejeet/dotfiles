import argparse
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.features import agent_integration as agent
from kitty_toolkit.util import KittyToolsError


def cfg():
    return Config({**DEFAULTS})


class EventTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_append_and_read(self):
        agent.append_event(cfg(), 1, 12.5, "make test", "/tmp")
        events = agent.read_events(cfg())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["exit"], 1)
        self.assertEqual(events[0]["command"], "make test")
        self.assertEqual(agent.events_path(cfg()).stat().st_mode & 0o777, 0o600)

    def test_sanitizes_tabs(self):
        agent.append_event(cfg(), 0, 0.1, "echo\tone\ntwo")
        events = agent.read_events(cfg())
        self.assertNotIn("\t", events[0]["command"])
        self.assertNotIn("\n", events[0]["command"])


class NotifyTests(unittest.TestCase):
    def test_argv(self):
        argv = agent.notify_argv(
            "Title", "Body", urgency="critical", icon="error",
            buttons=["Approve", "Deny"], wait=True, identifier="x",
        )
        self.assertEqual(argv[:3], ["kitten", "notify", "--app-name"])
        self.assertIn("--wait-till-closed", argv)
        self.assertIn("Approve", argv)
        self.assertIn("critical", argv)
        self.assertEqual(argv[-2:], ["Title", "Body"])

    def test_hook_never_executes(self):
        payload = {"event": "permission_request", "message": "rm -rf /", "command": "rm -rf /"}
        fake = mock.Mock()
        fake.buffer = io.BytesIO(json.dumps(payload).encode())
        with mock.patch.object(agent.sys, "stdin", fake):
            with mock.patch.object(agent, "notify") as notify:
                self.assertEqual(agent.cmd_hook(argparse.Namespace(), cfg()), 0)
        notify.assert_called_once()
        self.assertEqual(notify.call_args.kwargs["urgency"], "critical")

    def test_hook_rejects_large_payload(self):
        fake = mock.Mock()
        fake.buffer = io.BytesIO(b"{" + b"x" * agent.MAX_HOOK_BYTES + b"}")
        with mock.patch.object(agent.sys, "stdin", fake):
            with self.assertRaises(KittyToolsError):
                agent.cmd_hook(argparse.Namespace(), cfg())


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_lifecycle(self):
        args = argparse.Namespace(id="abcd1234", title="Allow?", body=["network"], wait=False, timeout=1)
        with mock.patch.object(agent, "notify") as notify:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(agent.cmd_request(args, cfg()), 0)
        notify.assert_called_once()
        self.assertEqual(len(agent.pending_requests()), 1)
        decide = argparse.Namespace(id="abcd1234", decision="approve")
        self.assertEqual(agent.cmd_decide(decide, cfg()), 0)
        self.assertEqual(agent.decision_for("abcd1234"), "approved")
        self.assertEqual(agent.pending_requests(), [])

    def test_unknown_request(self):
        with self.assertRaises(KittyToolsError):
            agent.cmd_decide(argparse.Namespace(id="deadbeef", decision="deny"), cfg())

    def test_invalid_id(self):
        with self.assertRaises(KittyToolsError):
            agent.validate_id("../etc")


class ShellTests(unittest.TestCase):
    def test_shell_init_guards(self):
        text = agent.shell_init(cfg())
        self.assertIn("KITTY_WINDOW_ID", text)
        self.assertIn("__KITTY_TOOLS_AGENT_LOADED", text)
        self.assertIn("PROMPT_COMMAND", text)
        self.assertIn("__KT_MIN=10", text)

    def test_done_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"XDG_STATE_HOME": tmp}):
                args = argparse.Namespace(exit_code=2, seconds=30, command="sleep 30", cwd="/tmp", notify=True)
                with mock.patch.object(agent, "notify") as notify:
                    agent.cmd_done(args, cfg())
                self.assertEqual(len(agent.read_events(cfg())), 1)
                notify.assert_called_once()


if __name__ == "__main__":
    unittest.main()
