import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitty_toolkit.config import ConfigError, default_config_path, load_config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "toolkit.toml"
        self.env = mock.patch.dict(os.environ, {"KITTY_TOOLS_CONFIG": str(self.path)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_defaults_without_file(self):
        cfg = load_config()
        self.assertTrue(cfg.feature_enabled("remote-files"))
        self.assertEqual(cfg.get("ssh.control_persist"), "10m")
        self.assertIsNone(cfg.get("nope.nope"))

    def test_toml_merge_and_disable(self):
        self.path.write_text(
            '[general]\nlog_level = "info"\n[features]\n"remote-files" = false\n[ssh]\ncontrol_persist = "1h"\n',
            encoding="utf-8",
        )
        cfg = load_config()
        self.assertEqual(cfg.get("general.log_level"), "info")
        self.assertEqual(cfg.get("ssh.control_persist"), "1h")
        self.assertEqual(cfg.get("ssh.reconnect_attempts"), 2)  # default preserved
        self.assertFalse(cfg.feature_enabled("remote-files"))
        self.assertTrue(cfg.feature_enabled("remote-browser"))

    def test_invalid_toml(self):
        self.path.write_text("not = [valid", encoding="utf-8")
        with self.assertRaises(ConfigError):
            load_config()

    def test_unknown_sections(self):
        self.path.write_text("[typo]\nx = 1\n", encoding="utf-8")
        self.assertIn("typo", load_config().unknown_sections())

    def test_default_path_respects_xdg(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/example-config"}):
            self.assertEqual(default_config_path(), Path("/tmp/example-config/kitty/toolkit.toml"))


if __name__ == "__main__":
    unittest.main()
