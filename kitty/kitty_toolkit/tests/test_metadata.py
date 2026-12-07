import json
import unittest
from pathlib import Path

from kitty_toolkit.core import discover_features, features_dir

REQUIRED = {"name", "command", "summary", "status", "implementation", "branch", "requires", "commands", "limitations"}


class MetadataTests(unittest.TestCase):
    def test_sidecars_are_valid(self):
        for meta in features_dir().glob("*.json"):
            data = json.loads(meta.read_text(encoding="utf-8"))
            missing = REQUIRED - set(data)
            self.assertFalse(missing, f"{meta.name} missing {sorted(missing)}")
            self.assertTrue(data["command"].islower(), meta.name)
            self.assertIsInstance(data["requires"], list)
            self.assertIsInstance(data["commands"], list)

    def test_commands_are_unique(self):
        commands = [spec["command"] for spec in discover_features()]
        self.assertEqual(len(commands), len(set(commands)))

    def test_modules_exist(self):
        for spec in discover_features():
            module = Path(__file__).resolve().parents[1] / "features" / (spec["name"].replace("-", "_") + ".py")
            self.assertTrue(module.exists(), f"missing module for {spec['name']}: {module}")


if __name__ == "__main__":
    unittest.main()
