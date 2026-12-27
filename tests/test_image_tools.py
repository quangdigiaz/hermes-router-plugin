"""Tests for the AgyRoute router_image tool (/v1/images/generations)."""

from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from hermes_router_hermes import image_tools  # noqa: E402
from hermes_router_hermes.client import RouterError  # noqa: E402


class FakeCtx:
    def __init__(self) -> None:
        self.tools = []

    def register_tool(self, **kwargs):
        self.tools.append(kwargs)


class ImageToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_env = dict(os.environ)
        for key in list(os.environ):
            if key.startswith("AGYROUTE_") or key.startswith("HERMES_ROUTER_"):
                os.environ.pop(key, None)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._saved_env)

    def test_register_exposes_router_image_under_router_image_toolset(self) -> None:
        ctx = FakeCtx()
        image_tools.register(ctx)
        self.assertEqual(len(ctx.tools), 1)
        tool = ctx.tools[0]
        self.assertEqual(tool["name"], "router_image")
        self.assertEqual(tool["toolset"], "router_image")
        self.assertEqual(tool["requires_env"], ["AGYROUTE_URL"])
        self.assertFalse(tool["check_fn"]())
        os.environ["AGYROUTE_URL"] = "https://api.agyroute.dev"
        self.assertTrue(tool["check_fn"]())

    def test_unconfigured_returns_not_configured(self) -> None:
        out = json.loads(image_tools.handle_image({"prompt": "a cat"}))
        self.assertFalse(out["success"])
        self.assertEqual(out["error_code"], "not_configured")

    def test_empty_prompt_returns_bad_request(self) -> None:
        os.environ["AGYROUTE_URL"] = "https://api.agyroute.dev"
        out = json.loads(image_tools.handle_image({"prompt": "   "}))
        self.assertFalse(out["success"])
        self.assertEqual(out["error_code"], "bad_request")

    def test_invalid_combo_returns_bad_request(self) -> None:
        os.environ["AGYROUTE_URL"] = "https://api.agyroute.dev"
        out = json.loads(image_tools.handle_image({"prompt": "sunset", "combo": "image/standard"}))
        self.assertFalse(out["success"])
        self.assertEqual(out["error_code"], "bad_request")

    def test_preset_combos_map_to_canonical_agyroute_image_combos(self) -> None:
        os.environ["AGYROUTE_URL"] = "https://api.agyroute.dev"
        os.environ["AGYROUTE_KEY"] = "sk-test"
        cases = [
            (None, "image/quality"),
            ("quality", "image/quality"),
            ("nanobana", "image/nanobana"),
            ("gpt", "image/gpt"),
            ("image/nanobana", "image/nanobana"),
        ]
        for combo_arg, expected_model in cases:
            posted = {}

            def fake_post(self_client, path, body, timeout_s):
                posted["path"] = path
                posted["body"] = body
                return {"model": expected_model, "data": [{"url": "https://cdn.example.com/out.png"}]}

            with mock.patch.object(image_tools.RouterClient, "post", fake_post):
                args = {"prompt": "coffee cup", "size": "1536x1024"}
                if combo_arg is not None:
                    args["combo"] = combo_arg
                out = json.loads(image_tools.handle_image(args))
            self.assertTrue(out["success"])
            self.assertEqual(posted["path"], "/images/generations")
            self.assertEqual(posted["body"]["model"], expected_model)
            self.assertEqual(posted["body"]["size"], "1536x1024")
            self.assertEqual(out["combo"], expected_model)
            self.assertEqual(out["url"], "https://cdn.example.com/out.png")

    def test_b64_json_is_decoded_and_written_to_output_path(self) -> None:
        os.environ["HERMES_ROUTER_URL"] = "https://api.agyroute.dev"  # verify legacy env fallback too
        png_bytes = b"\x89PNG\r\n\x1a\nfake-png-bytes"
        b64 = base64.b64encode(png_bytes).decode("ascii")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "banner.png"
            with mock.patch.object(
                image_tools.RouterClient,
                "post",
                return_value={"model": "image/gpt", "data": [{"b64_json": b64, "revised_prompt": "refined"}]},
            ):
                out = json.loads(image_tools.handle_image({"prompt": "banner", "combo": "gpt", "output_path": str(target)}))
            self.assertTrue(out["success"])
            self.assertEqual(out["path"], str(target))
            self.assertEqual(target.read_bytes(), png_bytes)
            self.assertEqual(out["images"][0]["revised_prompt"], "refined")

    def test_router_error_surfaces_structured_error(self) -> None:
        os.environ["AGYROUTE_URL"] = "https://api.agyroute.dev"
        with mock.patch.object(
            image_tools.RouterClient,
            "post",
            side_effect=RouterError("insufficient credits", status=402),
        ):
            out = json.loads(image_tools.handle_image({"prompt": "logo"}))
        self.assertFalse(out["success"])
        self.assertEqual(out["error_code"], "http_402")
        self.assertIn("insufficient credits", out["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
