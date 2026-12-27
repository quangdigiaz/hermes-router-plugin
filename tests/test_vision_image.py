"""Image source resolution for the agyroute vision/OCR tools.

Run: ``python tests/test_vision_image.py`` (also collects under pytest).
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hermes_router_hermes.vision_image import DEFAULT_MAX_IMAGE_BYTES, ImageError, build_image_part  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8


class BuildImagePartTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name: str, data: bytes) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_http_url_passes_through(self):
        part = build_image_part("https://x.test/a.png")
        self.assertEqual(part, {"type": "image_url", "image_url": {"url": "https://x.test/a.png"}})

    def test_data_url_passes_through(self):
        part = build_image_part("data:image/png;base64,AAAA")
        self.assertEqual(part["image_url"]["url"], "data:image/png;base64,AAAA")

    def test_local_png_becomes_data_url(self):
        path = self._write("a.png", PNG)
        url = build_image_part(str(path))["image_url"]["url"]
        self.assertTrue(url.startswith("data:image/png;base64,"))

    def test_extension_is_not_trusted_magic_bytes_win(self):
        path = self._write("photo.png", b"\xff\xd8\xff\xe0" + b"\x00" * 8)
        self.assertTrue(build_image_part(str(path))["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_path_with_spaces_and_file_scheme(self):
        path = self._write("a b/c d.png", PNG)
        self.assertTrue(build_image_part(str(path))["image_url"]["url"].startswith("data:image/png;"))
        self.assertTrue(build_image_part(path.as_uri())["image_url"]["url"].startswith("data:image/png;"))

    def test_quoted_path_is_unwrapped(self):
        path = self._write("q.png", PNG)
        self.assertTrue(build_image_part(f'"{path}"')["image_url"]["url"].startswith("data:image/png;"))

    def test_non_image_rejected_without_network(self):
        path = self._write("note.txt", b"hello")
        with self.assertRaises(ImageError) as ctx:
            build_image_part(str(path))
        self.assertEqual(ctx.exception.code, "not_image")

    def test_too_large(self):
        path = self._write("big.png", PNG + b"\x00" * 3)
        with self.assertRaises(ImageError) as ctx:
            build_image_part(str(path), max_bytes=10)
        self.assertEqual(ctx.exception.code, "too_large")

    def test_missing_file(self):
        with self.assertRaises(ImageError) as ctx:
            build_image_part(str(self.root / "nope.png"))
        self.assertEqual(ctx.exception.code, "unreadable")

    def test_empty_and_blank(self):
        for value in ("", "   ", None):
            with self.assertRaises(ImageError) as ctx:
                build_image_part(value)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "empty")

    def test_default_limit_is_8_mib(self):
        self.assertEqual(DEFAULT_MAX_IMAGE_BYTES, 8 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
