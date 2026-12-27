"""Router vision lane call: path/body shape, retry policy and error taxonomy.

Run: ``python tests/test_vision_lane.py`` (also collects under pytest).
The router client is replaced by a scripted fake; ``sleep`` is injected so no
test waits.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hermes_router_hermes.client import RouterError  # noqa: E402
from hermes_router_hermes.vision_lane import LANE_ANALYZE, LANE_OCR, LANE_TEXT, run_lane  # noqa: E402

IMAGE = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
IMAGE_HTTP = {"type": "image_url", "image_url": {"url": "https://img.example/id.png"}}


def ok(text: str) -> dict:
    """Chat-lane (analyze) answer shape."""
    return {"choices": [{"message": {"content": text}}]}


def ok_parse(text: str, provider: str = "vietocr") -> dict:
    """documents/parse answer shape."""
    return {"provider": provider, "content": {"format": "markdown", "text": text, "length": len(text)}}


class FakeClient:
    def __init__(self, script: List[Any]) -> None:
        self.script = list(script)
        self.calls: List[dict] = []

    def post(self, path, body, timeout_s):
        self.calls.append({"path": path, "body": body, "timeout_s": timeout_s})
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item


def run(script, lane=LANE_OCR, model="combo/ocr", **kw):
    sleeps: List[float] = []
    client = FakeClient(script)
    result = run_lane(client, lane, model, IMAGE, "read it", sleep=sleeps.append, **kw)
    return result, client, sleeps


class RequestShapeTests(unittest.TestCase):
    def test_ocr_posts_to_documents_parse(self):
        result, client, _ = run([ok_parse("ABC")])
        call = client.calls[0]
        self.assertEqual(call["path"], "/documents/parse")
        self.assertEqual(call["body"]["model"], "combo/ocr")
        self.assertEqual(call["body"]["file"], "data:image/png;base64,AAAA")
        self.assertEqual(call["body"]["ocr"], "allow")
        self.assertNotIn("messages", call["body"])
        self.assertEqual(call["timeout_s"], 90.0)
        self.assertTrue(result.ok)
        self.assertEqual((result.text, result.model, result.attempts), ("ABC", "vietocr", 1))

    def test_ocr_http_url_goes_into_url_field(self):
        sleeps: List[float] = []
        client = FakeClient([ok_parse("ABC")])
        result = run_lane(client, LANE_OCR, "combo/ocr", IMAGE_HTTP, "x", sleep=sleeps.append)
        self.assertEqual(client.calls[0]["body"]["url"], "https://img.example/id.png")
        self.assertNotIn("file", client.calls[0]["body"])
        self.assertTrue(result.ok)

    def test_ocr_mode_consent_is_forwarded(self):
        sleeps: List[float] = []
        client = FakeClient([ok_parse("ABC")])
        run_lane(client, LANE_OCR, "combo/ocr", IMAGE, "x", sleep=sleeps.append, ocr_mode="local")
        self.assertEqual(client.calls[0]["body"]["ocr"], "local")

    def test_analyze_posts_to_chat_completions(self):
        _, client, _ = run([ok("a cat")], lane=LANE_ANALYZE, model="combo/vision")
        self.assertEqual(client.calls[0]["path"], "/chat/completions")
        self.assertEqual(client.calls[0]["body"]["model"], "combo/vision")
        content = client.calls[0]["body"]["messages"][0]["content"]
        self.assertEqual([part["type"] for part in content], ["text", "image_url"])

    def test_text_lane_sends_plain_text_without_an_image(self):
        client = FakeClient([ok("120")])
        result = run_lane(client, LANE_TEXT, "agent/aux", None, "total?", sleep=lambda _s: None)
        self.assertEqual(client.calls[0]["path"], "/chat/completions")
        self.assertEqual(client.calls[0]["body"]["messages"], [{"role": "user", "content": "total?"}])
        self.assertEqual((result.ok, result.text), (True, "120"))


class RetryTests(unittest.TestCase):
    def test_504_html_then_success(self):
        result, client, sleeps = run([RouterError("gateway", status=504, body="<html>504</html>"), ok_parse("fine")])
        self.assertTrue(result.ok)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(len(sleeps), 1)
        self.assertTrue(2.0 <= sleeps[0] <= 2.5, sleeps)

    def test_html_body_with_unexpected_status_is_retried(self):
        result, _, _ = run([RouterError("x", status=400, body="  <!DOCTYPE html><html>"), ok_parse("fine")])
        self.assertTrue(result.ok)
        self.assertEqual(result.attempts, 2)

    def test_429_honours_retry_after_and_caps_it(self):
        _, _, sleeps = run([RouterError("slow", status=429, retry_after_s=7), ok_parse("x")])
        self.assertEqual(sleeps, [7])
        _, _, sleeps = run([RouterError("slow", status=429, retry_after_s=99), ok_parse("x")])
        self.assertEqual(sleeps, [30])

    def test_exhausted_after_three_attempts_without_html_leak(self):
        result, client, _ = run([RouterError("bad", status=503, body="<html>" + "x" * 500)])
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, "transient_exhausted")
        self.assertEqual(result.attempts, 3)
        self.assertEqual(len(client.calls), 3)
        self.assertNotIn("<html", result.error.lower())
        self.assertLessEqual(len(result.error), 120)

    def test_unreachable_is_retried_then_reported(self):
        result, client, _ = run([RouterError("cannot reach host: refused")])
        self.assertEqual(result.error_code, "unreachable")
        self.assertEqual(len(client.calls), 3)


class FatalErrorTests(unittest.TestCase):
    def assertFatal(self, error, code):
        result, client, sleeps = run([error])
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, code)
        self.assertEqual((result.attempts, len(client.calls), sleeps), (1, 1, []))

    def test_401_and_403_are_auth(self):
        self.assertFatal(RouterError("no", status=401), "auth")
        self.assertFatal(RouterError("no", status=403), "auth")

    def test_402_is_billing(self):
        self.assertFatal(RouterError("pay", status=402), "billing")

    def test_model_no_vision(self):
        self.assertFatal(RouterError("x", status=400, body='{"code":"model_no_vision"}'), "no_vision")

    def test_other_4xx_is_bad_request(self):
        self.assertFatal(RouterError("x", status=400, body='{"error":"nope"}'), "bad_request")
        self.assertFatal(RouterError("x", status=404), "bad_request")


class ContentTests(unittest.TestCase):
    def test_classifier_verdict_is_error(self):
        for text in ("User Safety: safe", "user safety: unsafe\nCategories: S1"):
            result, _, _ = run([ok(text)], lane=LANE_ANALYZE, model="combo/vision")
            self.assertFalse(result.ok, text)
            self.assertEqual(result.error_code, "classifier_output", text)

    def test_classifier_then_real_text_recovers(self):
        result, _, _ = run([ok("User Safety: safe"), ok("Real text")], lane=LANE_ANALYZE, model="combo/vision")
        self.assertTrue(result.ok)
        self.assertEqual(result.text, "Real text")

    def test_empty_content_retried_once_then_reported(self):
        result, client, _ = run([ok_parse("   ")])
        self.assertEqual(result.error_code, "empty")
        self.assertEqual(len(client.calls), 2)

    def test_missing_content_is_empty(self):
        result, _, _ = run([{"id": "x"}])
        self.assertEqual(result.error_code, "empty")

    def test_content_parts_list_is_joined(self):
        payload = {"choices": [{"message": {"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}}]}
        result, _, _ = run([payload], lane=LANE_ANALYZE, model="combo/vision")
        self.assertEqual(result.text, "ab")


if __name__ == "__main__":
    unittest.main()
