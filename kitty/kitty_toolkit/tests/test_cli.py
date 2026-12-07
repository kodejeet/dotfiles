import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
BIN = ROOT / "bin" / "kitty-tools"


def run(*args, env=None):
    merged = dict(os.environ)
    merged.setdefault("PYTHONPATH", str(ROOT / "kitty"))
    if env:
        merged.update(env)
    return subprocess.run([str(BIN), *args], text=True, capture_output=True, env=merged, timeout=30)


class CliTests(unittest.TestCase):
    def test_version(self):
        proc = run("--version")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("kitty-tools", proc.stdout)

    def test_features_json(self):
        proc = run("features", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsInstance(json.loads(proc.stdout), list)

    def test_config_path_uses_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "toolkit.toml"
            proc = run("config", "path", env={"KITTY_TOOLS_CONFIG": str(target)})
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(target))

    def test_unknown_command_fails(self):
        proc = run("definitely-not-a-command")
        self.assertNotEqual(proc.returncode, 0)

    def test_help_lists_core_commands(self):
        proc = run("--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for command in ("doctor", "features", "bench", "install", "rollback"):
            self.assertIn(command, proc.stdout)


if __name__ == "__main__":
    unittest.main()
