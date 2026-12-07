import argparse
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kitty_toolkit.features import remote_images
from kitty_toolkit.util import KittyToolsError


def ns(**kw):
    base = {"align": None, "width": None, "height": None, "scale_up": False, "transfer_mode": None}
    base.update(kw)
    return argparse.Namespace(**base)


class SpecTests(unittest.TestCase):
    def test_local_and_remote(self):
        self.assertEqual(remote_images.parse_image_spec("/tmp/a.png"), (None, "/tmp/a.png"))
        self.assertEqual(remote_images.parse_image_spec("shot.png"), (None, "shot.png"))
        self.assertEqual(remote_images.parse_image_spec("server:/tmp/a.png"), ("server", "/tmp/a.png"))

    def test_remote_home_expr(self):
        self.assertEqual(remote_images.remote_path_expr("~/a b.png"), '"$HOME"/\'a b.png\'')

    def test_url_policy(self):
        self.assertEqual(remote_images.validate_url("https://example.com/a.png"), "https://example.com/a.png")
        for url in ("file:///etc/passwd", "ftp://example.com/a", "https://user:pass@example.com/a", "https://a b/"):
            with self.assertRaises(KittyToolsError):
                remote_images.validate_url(url)

    def test_icat_argv(self):
        argv = remote_images.icat_argv("x.png", ns(align="left", width=40, height=20, scale_up=True), remote=True)
        self.assertEqual(argv[:2], ["kitten", "icat"])
        self.assertIn("--place", argv)
        self.assertIn("40x20@0x0", argv)
        self.assertIn("--scale-up", argv)
        self.assertEqual(argv[argv.index("--transfer-mode") + 1], "stream")


class DownloadTests(unittest.TestCase):
    def test_size_limit(self):
        payload = b"x" * 100

        class Response:
            headers = {}
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def read(self, n):
                return payload if not hasattr(self, "done") else b""
        # Simpler fake: return once then EOF.
        class Once(Response):
            def __init__(self):
                self.calls = 0
            def read(self, n):
                self.calls += 1
                return payload if self.calls == 1 else b""

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "img"
            with mock.patch("urllib.request.urlopen", return_value=Once()):
                with self.assertRaises(KittyToolsError):
                    remote_images._download_url("https://example.com/a.png", target, limit=50)


if __name__ == "__main__":
    unittest.main()
