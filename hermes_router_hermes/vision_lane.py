"""Call one of the router's image lanes and classify what comes back.

Three lanes, three request shapes:

* ``LANE_OCR``      ``/documents/parse`` — verbatim extraction by dedicated OCR
  engines (``combo/ocr``), billed per call as ``documentParse``.
* ``LANE_ANALYZE``  ``/chat/completions`` — interpretation of the image by a
  multimodal LLM (``combo/vision``), billed as llm tokens.
* ``LANE_TEXT``     ``/chat/completions`` — text only, no image: applies the
  caller's extraction rule to text that OCR already read.

Tools registered by a Hermes plugin do not pass through Hermes' auxiliary retry
ladder, so the retry policy lives here: transient failures (429/502/503/504/524,
an HTML error page, an unreadable body, a dropped connection) are retried with
backoff; auth, billing and request errors are reported at once.
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple

from .client import RouterClient, RouterError

LANE_OCR = "ocr"
LANE_ANALYZE = "analyze"
LANE_TEXT = "text"
_PATHS = {LANE_OCR: "/documents/parse", LANE_ANALYZE: "/chat/completions", LANE_TEXT: "/chat/completions"}

DEFAULT_TIMEOUT_S = 90.0
DEFAULT_MAX_RETRIES = 2
_TRANSIENT_STATUS = {429, 502, 503, 504, 524}
_MAX_BACKOFF_S = 10.0
_MAX_RETRY_AFTER_S = 30.0
_MAX_ERROR_CHARS = 120

# A guard/classifier member that slipped into a vision pool answers with a verdict, not a reading.
_CLASSIFIER_RE = re.compile(r"^\s*user\s+safety\s*:\s*(safe|unsafe)\b", re.IGNORECASE)


@dataclass(frozen=True)
class LaneResult:
    ok: bool
    text: str = ""
    error_code: str = ""
    error: str = ""
    model: str = ""
    attempts: int = 0


def _clip(message: str) -> str:
    text = " ".join(str(message or "").split())
    return text[:_MAX_ERROR_CHARS]


def _looks_like_html(body: str) -> bool:
    head = (body or "").lstrip()[:200].lower()
    return head.startswith(("<html", "<!doctype", "<head")) or "<html" in head


def _content_text(payload: Dict[str, Any]) -> str:
    choices = payload.get("choices") if isinstance(payload, dict) else None
    message = choices[0].get("message") if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content.strip() if isinstance(content, str) else ""


def _parse_text(payload: Dict[str, Any]) -> Tuple[str, str]:
    """documents/parse answer → (extracted text, provider id)."""
    content = payload.get("content") if isinstance(payload, dict) else None
    text = content.get("text") if isinstance(content, dict) else None
    provider = payload.get("provider") if isinstance(payload, dict) else None
    return (text.strip() if isinstance(text, str) else "", str(provider or ""))


def _fatal_code(exc: RouterError) -> Optional[str]:
    """Error code for a failure that must not be retried, else None."""
    status = exc.status
    if status in (401, 403):
        return "auth"
    if status == 402:
        return "billing"
    if status is not None and 400 <= status < 500 and status not in _TRANSIENT_STATUS and not _looks_like_html(exc.body):
        return "no_vision" if "model_no_vision" in (exc.body or "") else "bad_request"
    return None


def _delay(retry_index: int, exc: Optional[RouterError]) -> float:
    if exc is not None and exc.status == 429 and exc.retry_after_s is not None:
        return min(exc.retry_after_s, _MAX_RETRY_AFTER_S)
    return min(2.0 * (2 ** retry_index) + random.uniform(0, 0.5), _MAX_BACKOFF_S)


def _ocr_body(model: str, image_part: Dict[str, Any], ocr_mode: str) -> Dict[str, Any]:
    """documents/parse takes bytes, not chat messages: a data URI goes into
    ``file``, an http(s) reference into ``url`` (SSRF-guarded upstream)."""
    url = ""
    if isinstance(image_part, dict):
        image_url = image_part.get("image_url")
        if isinstance(image_url, dict):
            url = str(image_url.get("url") or "")
    body: Dict[str, Any] = {"model": model, "ocr": ocr_mode}
    if url.startswith("data:"):
        body["file"] = url
    else:
        body["url"] = url
    return body


def run_lane(
    client: RouterClient,
    lane: str,
    model: str,
    image_part: Optional[Dict[str, Any]],
    prompt: str,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    max_retries: int = DEFAULT_MAX_RETRIES,
    sleep: Callable[[float], None] = time.sleep,
    ocr_mode: str = "allow",
) -> LaneResult:
    if lane == LANE_OCR:
        body = _ocr_body(model, image_part or {}, ocr_mode)
    elif lane == LANE_TEXT:
        body = {"model": model, "stream": False, "messages": [{"role": "user", "content": prompt}]}
    else:
        body = {
            "model": model,
            "stream": False,
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, image_part]}],
        }
    path = _PATHS[lane]
    attempts = 0
    content_retries = 0
    last_code, last_error = "transient_exhausted", "the router did not answer in time"
    pending: Optional[RouterError] = None

    while attempts <= max_retries:
        if attempts:
            sleep(_delay(attempts - 1, pending))
        attempts += 1
        pending = None
        try:
            payload = client.post(path, body, timeout_s)
        except RouterError as exc:
            fatal = _fatal_code(exc)
            if fatal:
                return LaneResult(False, error_code=fatal, error=_clip(str(exc)), model=model, attempts=attempts)
            pending = exc
            reachable = exc.status is not None
            last_code = "transient_exhausted" if reachable else "unreachable"
            last_error = _clip("the router returned an unusable answer" if _looks_like_html(exc.body) else str(exc))
            continue

        if lane == LANE_OCR:
            text, provider = _parse_text(payload)
            served = provider or model
        else:
            text, served = _content_text(payload), model
        if text and not _CLASSIFIER_RE.match(text):
            return LaneResult(True, text=text, model=served, attempts=attempts)
        last_code = "classifier_output" if text else "empty"
        last_error = "the model returned a safety verdict instead of a reading" if text else "the model returned no content"
        content_retries += 1
        if content_retries > 1:
            break

    return LaneResult(False, error_code=last_code, error=_clip(last_error), model=model, attempts=attempts)
