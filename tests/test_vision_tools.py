"""router_ocr / router_vision: schemas, handlers and registration.

Run: ``python tests/test_vision_tools.py`` (also collects under pytest).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hermes_router_hermes import vision_tools  # noqa: E402
from hermes_router_hermes.vision_lane import LANE_ANALYZE, LANE_OCR, LANE_TEXT, LaneResult  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
ENV = {"HERMES_ROUTER_URL": "http://localhost:20128"}


class FakeCtx:
    def __init__(self):
        self.tools = {}

    def register_tool(self, **kwargs):
        self.tools[kwargs["name"]] = kwargs


class FakeLane:
    def __init__(self, result):
        self.results = list(result) if isinstance(result, (list, tuple)) else [result]
        self.calls = []

    def __call__(self, client, lane, model, image_part, prompt, **kw):
        self.calls.append({"lane": lane, "model": model, "image_part": image_part, "prompt": prompt, **kw})
        return self.results[min(len(self.calls), len(self.results)) - 1]


def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES_ROUTER_", "AGYROUTE_"))}
    env.update(extra or {})
    return mock.patch.dict(os.environ, env, clear=True)


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.ctx = FakeCtx()
        vision_tools.register(self.ctx)

    def test_two_tools_one_toolset_no_builtin_clash(self):
        self.assertEqual(set(self.ctx.tools), {"router_ocr", "router_vision"})
        self.assertNotIn("vision_analyze", self.ctx.tools)
        for tool in self.ctx.tools.values():
            self.assertEqual(tool["toolset"], "router_vision")
            self.assertIs(tool["is_async"], False)
            self.assertEqual(tool["requires_env"], ["AGYROUTE_URL"])
            self.assertEqual(tool["schema"]["name"], tool["name"])

    def test_schema_required_params_and_no_model_param(self):
        ocr = self.ctx.tools["router_ocr"]["schema"]["parameters"]
        vision = self.ctx.tools["router_vision"]["schema"]["parameters"]
        self.assertEqual(ocr["required"], ["image"])
        self.assertEqual(vision["required"], ["image", "question"])
        for params in (ocr, vision):
            self.assertNotIn("model", params["properties"])

    def test_descriptions_name_no_foreign_tools_and_say_when_not_to_use(self):
        for tool in self.ctx.tools.values():
            text = tool["schema"]["description"]
            for foreign in ("vision_analyze", "web_search", "terminal"):
                self.assertNotIn(foreign, text)
        self.assertIn("verbatim", self.ctx.tools["router_ocr"]["schema"]["description"].lower())
        self.assertIn("agyroute", self.ctx.tools["router_vision"]["schema"]["description"].lower())

    def test_check_fn_follows_env(self):
        check = self.ctx.tools["router_ocr"]["check_fn"]
        with clean_env():
            self.assertFalse(check())
        with clean_env(ENV):
            self.assertTrue(check())

    def test_register_survives_host_without_register_tool(self):
        vision_tools.register(object())


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.png = Path(self.tmp.name) / "a.png"
        self.png.write_bytes(PNG)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, handler, args, lane_result, env=ENV):
        fake = FakeLane(lane_result)
        with clean_env(env), mock.patch.object(vision_tools, "run_lane", fake):
            raw = handler(args)
        self.assertIsInstance(raw, str)
        return json.loads(raw), fake

    def test_ocr_success_shape_and_default_model(self):
        out, fake = self.call(vision_tools.handle_ocr, {"image": str(self.png)}, LaneResult(True, text="ABC", model="vietocr", attempts=1))
        self.assertEqual(out, {"success": True, "text": "ABC", "model": "vietocr"})
        self.assertEqual((fake.calls[0]["lane"], fake.calls[0]["model"]), (LANE_OCR, "combo/ocr"))
        self.assertEqual(len(fake.calls), 1)

    OCR_ARGS = {"instructions": "only the {text} total"}

    def test_ocr_instructions_filter_the_text_that_was_read(self):
        out, fake = self.call(
            vision_tools.handle_ocr, {"image": str(self.png), **self.OCR_ARGS},
            [LaneResult(True, text="Shop A\nTotal 120", model="vietocr"), LaneResult(True, text="120", model="agent/aux")],
        )
        self.assertEqual(out, {
            "success": True, "text": "120", "full_text": "Shop A\nTotal 120", "instructions_applied": True, "model": "vietocr",
        })
        self.assertEqual([c["lane"] for c in fake.calls], [LANE_OCR, LANE_TEXT])
        second = fake.calls[1]
        self.assertEqual((second["model"], second["image_part"]), ("agent/aux", None))
        self.assertIn("only the {text} total", second["prompt"])
        self.assertEqual(second["prompt"].count("Shop A\nTotal 120"), 1)
        self.assertIn("<document>\nShop A", second["prompt"])

    def test_ocr_instructions_failure_returns_the_full_text_and_says_so(self):
        out, _ = self.call(
            vision_tools.handle_ocr, {"image": str(self.png), **self.OCR_ARGS},
            [LaneResult(True, text="Total 120", model="vietocr"), LaneResult(False, error_code="billing", error="no plan")],
        )
        self.assertTrue(out["success"])
        self.assertEqual((out["text"], out["full_text"], out["instructions_applied"]), ("Total 120", "Total 120", False))
        self.assertIn("no plan", out["note"])

    def test_ocr_instructions_never_send_text_out_in_local_mode(self):
        out, fake = self.call(
            vision_tools.handle_ocr, {"image": str(self.png), **self.OCR_ARGS},
            LaneResult(True, text="Total 120", model="vietocr"), env={**ENV, "AGYROUTE_OCR_MODE": "local"},
        )
        self.assertEqual([c["lane"] for c in fake.calls], [LANE_OCR])
        self.assertEqual((out["text"], out["instructions_applied"]), ("Total 120", False))

    def test_ocr_failure_skips_the_instructions_step(self):
        out, fake = self.call(
            vision_tools.handle_ocr, {"image": str(self.png), **self.OCR_ARGS}, LaneResult(False, error_code="auth", error="no"),
        )
        self.assertEqual((out["success"], len(fake.calls)), (False, 1))

    def test_ocr_instructions_use_the_configured_aux_combo(self):
        _, fake = self.call(
            vision_tools.handle_ocr, {"image": str(self.png), **self.OCR_ARGS},
            LaneResult(True, text="x"), env={**ENV, "AGYROUTE_AUX_MODEL": "agent/workhorse"},
        )
        self.assertEqual(fake.calls[1]["model"], "agent/workhorse")

    def test_vision_uses_question_and_pro_model(self):
        out, fake = self.call(
            vision_tools.handle_vision, {"image": str(self.png), "question": "what is this?"},
            LaneResult(True, text="a cat", model="combo/vision", attempts=1),
        )
        self.assertEqual(out, {"success": True, "analysis": "a cat", "model": "combo/vision"})
        self.assertEqual((fake.calls[0]["lane"], fake.calls[0]["model"], fake.calls[0]["prompt"]), (LANE_ANALYZE, "combo/vision", "what is this?"))

    def test_model_and_timeout_come_from_env(self):
        env = {**ENV, "HERMES_ROUTER_OCR_MODEL": "vision/custom", "HERMES_ROUTER_VISION_TIMEOUT_S": "45"}
        _, fake = self.call(vision_tools.handle_ocr, {"image": str(self.png)}, LaneResult(True, text="x"), env=env)
        self.assertEqual((fake.calls[0]["model"], fake.calls[0]["timeout_s"]), ("vision/custom", 45.0))

    def test_lane_failure_becomes_error_json(self):
        out, _ = self.call(vision_tools.handle_ocr, {"image": str(self.png)}, LaneResult(False, error_code="auth", error="no"))
        self.assertEqual(out, {"success": False, "error_code": "auth", "error": "no"})

    def test_bad_inputs_never_raise_and_skip_the_network(self):
        txt = Path(self.tmp.name) / "n.txt"
        txt.write_text("hello")
        for args, code in (
            ({}, "empty"), ({"image": "/no/such.png"}, "unreadable"), ({"image": str(txt)}, "not_image"),
        ):
            out, fake = self.call(vision_tools.handle_ocr, args, LaneResult(True, text="never"))
            self.assertEqual((out["success"], out["error_code"]), (False, code))
            self.assertEqual(fake.calls, [])

    def test_vision_requires_question(self):
        out, fake = self.call(vision_tools.handle_vision, {"image": str(self.png)}, LaneResult(True, text="x"))
        self.assertEqual((out["success"], out["error_code"]), (False, "bad_request"))
        self.assertEqual(fake.calls, [])

    def test_unconfigured_router_is_reported(self):
        out, _ = self.call(vision_tools.handle_ocr, {"image": str(self.png)}, LaneResult(True, text="x"), env={})
        self.assertEqual((out["success"], out["error_code"]), (False, "not_configured"))

    def test_unexpected_exception_is_contained(self):
        def boom(*a, **k):
            raise RuntimeError("kaboom")

        with clean_env(ENV), mock.patch.object(vision_tools, "run_lane", boom):
            out = json.loads(vision_tools.handle_ocr({"image": str(self.png)}))
        self.assertEqual((out["success"], out["error_code"]), (False, "internal"))
        self.assertNotIn("kaboom", json.dumps(out))


if __name__ == "__main__":
    unittest.main()
