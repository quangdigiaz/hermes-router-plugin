"""``router_ocr`` and ``router_vision`` — the agyroute image lanes as Hermes tools.

Why two tools instead of one: the router bills and shapes them differently.
``router_ocr`` extracts text verbatim (``combo/ocr`` on ``documents/parse``);
``router_vision`` interprets an image (chat lane). The names deliberately differ
from Hermes' built-in ``vision_analyze``: a plugin tool that shadows a built-in is
refused by the host unless the operator opts in.

Handlers return JSON strings and never raise; the model that is used is decided by
configuration, never by the calling agent.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict

from .client import RouterClient
from .config import RouterConfig, load_config
from .vision_image import ImageError, build_image_part
from .vision_lane import LANE_ANALYZE, LANE_OCR, LaneResult, run_lane

TOOLSET = "router_vision"
DEFAULT_OCR_INSTRUCTIONS = "Extract all text exactly as it appears. Do not interpret or summarize."

_IMAGE_PARAM = {
    "type": "string",
    "description": "Image to read: an http(s) URL, a local file path, or a data:image URL.",
}

OCR_SCHEMA: Dict[str, Any] = {
    "name": "router_ocr",
    "description": (
        "Read the text in an image verbatim (scans, ID cards, receipts, screenshots) through the agyroute "
        "OCR lane. Returns the text exactly as printed. Use it to transcribe; it does not describe or interpret."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "image": _IMAGE_PARAM,
            "instructions": {
                "type": "string",
                "description": "Optional extraction rule, for example which fields to return.",
            },
        },
        "required": ["image"],
    },
}

VISION_SCHEMA: Dict[str, Any] = {
    "name": "router_vision",
    "description": (
        "Describe an image or answer a question about it through agyroute (photos, charts, UI, diagrams). "
        "Use it to understand or reason about what is shown; it is not for transcribing text exactly."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "image": _IMAGE_PARAM,
            "question": {"type": "string", "description": "What to find out about the image."},
        },
        "required": ["image", "question"],
    },
}


def _error(code: str, message: str) -> str:
    return json.dumps({"success": False, "error_code": code, "error": message}, ensure_ascii=False)


def _failure(result: LaneResult) -> str:
    return _error(result.error_code or "internal", result.error or "the request failed")


def _invoke(args: Any, lane: str, prompt_for: Callable[[Dict[str, Any]], str], key: str) -> str:
    try:
        args = args if isinstance(args, dict) else {}
        cfg: RouterConfig = load_config()
        if not cfg.configured:
            return _error("not_configured", "AGYROUTE_URL is not set")
        prompt = prompt_for(args)
        if not prompt:
            return _error("bad_request", "a question is required")
        try:
            image_part = build_image_part(args.get("image"), cfg.vision_max_bytes)
        except ImageError as exc:
            return _error(exc.code, str(exc))
        model = cfg.ocr_model if lane == LANE_OCR else cfg.vision_model
        result = run_lane(
            RouterClient(cfg.base_url, cfg.api_key), lane, model, image_part, prompt,
            timeout_s=cfg.vision_timeout_s, ocr_mode=cfg.ocr_mode,
        )
        if not result.ok:
            return _failure(result)
        return json.dumps({"success": True, key: result.text, "model": result.model}, ensure_ascii=False)
    except Exception:  # a tool handler must never raise into the agent loop
        return _error("internal", "the image tool failed unexpectedly")


def handle_ocr(args: Dict[str, Any], **_: Any) -> str:
    return _invoke(args, LANE_OCR, lambda a: str(a.get("instructions") or "").strip() or DEFAULT_OCR_INSTRUCTIONS, "text")


def handle_vision(args: Dict[str, Any], **_: Any) -> str:
    return _invoke(args, LANE_ANALYZE, lambda a: str(a.get("question") or "").strip(), "analysis")


def _available() -> bool:
    return load_config().configured


def register(ctx: Any) -> None:
    register_tool = getattr(ctx, "register_tool", None)
    if not callable(register_tool):
        return
    for schema, handler, emoji in ((OCR_SCHEMA, handle_ocr, "🔎"), (VISION_SCHEMA, handle_vision, "👁️")):
        register_tool(
            name=schema["name"],
            toolset=TOOLSET,
            schema=schema,
            handler=handler,
            check_fn=_available,
            requires_env=["AGYROUTE_URL"],
            is_async=False,
            emoji=emoji,
        )
