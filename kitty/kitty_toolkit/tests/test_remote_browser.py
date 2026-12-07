import json
import unittest
from unittest import mock

from kitty_toolkit.config import Config, DEFAULTS
from kitty_toolkit.features import remote_browser
from kitty_toolkit.util import KittyToolsError


def cfg():
    return Config({**DEFAULTS})


class UrlTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(remote_browser.validate_url("https://example.com/a?b=1"), "https://example.com/a?b=1")

    def test_rejects_dangerous_schemes_and_credentials(self):
        for url in ("file:///etc/passwd", "javascript:alert(1)", "https://user:pass@example.com/", "https://a b/"):
            with self.assertRaises(KittyToolsError):
                remote_browser.validate_url(url)

    def test_callback_rewrites_loopback(self):
        for host in ("localhost", "127.0.0.1", "0.0.0.0"):
            url, port = remote_browser.callback_target(f"http://{host}:8080/cb?x=1")
            self.assertEqual(port, 8080)
            self.assertEqual(url, "http://localhost:8080/cb?x=1")

    def test_external_url_not_forwarded(self):
        url, port = remote_browser.callback_target("https://example.com:443/x")
        self.assertEqual(url, "https://example.com:443/x")
        self.assertIsNone(port)

    def test_invalid_port(self):
        with self.assertRaises(KittyToolsError):
            remote_browser.callback_target("http://localhost:99999/")


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = remote_browser.BrowserBridge(cfg(), socket_path=None, token="secret", host="server")

    def test_ping(self):
        self.assertTrue(self.bridge.handle({"action": "ping"})["ok"])

    def test_token_required(self):
        response = self.bridge.handle({"action": "open", "url": "https://example.com"})
        self.assertFalse(response["ok"])
        response = self.bridge.handle({"action": "open", "url": "https://example.com", "token": "wrong"})
        self.assertFalse(response["ok"])

    def test_open_forwards_loopback(self):
        with mock.patch.object(self.bridge, "_forward") as forward, mock.patch.object(self.bridge, "_open") as open_url:
            response = self.bridge.handle({
                "action": "open", "url": "http://localhost:9000/cb", "token": "secret",
            })
        self.assertTrue(response["ok"])
        forward.assert_called_once_with(9000)
        open_url.assert_called_once_with("http://localhost:9000/cb")

    def test_forward_range(self):
        with mock.patch.object(self.bridge, "_forward"):
            self.assertFalse(self.bridge.handle({"action": "forward", "port": 80, "token": "secret"})["ok"])

    def test_unknown_action(self):
        self.assertFalse(self.bridge.handle({"action": "nope", "token": "secret"})["ok"])


class FrameTests(unittest.TestCase):
    def test_roundtrip(self):
        payload = {"action": "ping"}
        self.assertEqual(remote_browser.decode_request(remote_browser.encode_request(payload)), payload)

    def test_rejects_bad_json(self):
        with self.assertRaises(KittyToolsError):
            remote_browser.decode_request(b"not json")


class ConnectTests(unittest.TestCase):
    def test_connect_shares_control_master(self):
        with mock.patch.object(remote_browser, "which", return_value="/usr/bin/kitten"):
            argv = remote_browser.connect_argv("server", "/tmp/b.sock", cfg(), ["-p", "2222"])
        joined = " ".join(argv)
        self.assertEqual(argv[:2], ["kitten", "ssh"])
        self.assertIn("ControlMaster=auto", argv)
        self.assertIn("ControlPath=", joined)
        self.assertIn("ControlPersist=", joined)
        self.assertIn("-R", argv)
        self.assertIn("/tmp/kitty-tools-browser.sock:/tmp/b.sock", argv)
        self.assertEqual(argv[-2:], ["-p", "2222"])

    def test_callback_opens_once(self):
        calls = []

        def fake_request(_sock, payload, timeout=5):
            calls.append(payload)
            return {"ok": True, "opened": payload["url"], "forwarded": 8080}

        with mock.patch.object(remote_browser, "read_token", return_value="secret"):
            with mock.patch.object(remote_browser, "bridge_request", side_effect=fake_request):
                args = mock.Mock(port=8080, socket=None)
                self.assertEqual(remote_browser.cmd_callback(args, cfg()), 0)
        self.assertEqual([c["action"] for c in calls], ["open"])
        self.assertEqual(calls[0]["url"], "http://localhost:8080/")


if __name__ == "__main__":
    unittest.main()
