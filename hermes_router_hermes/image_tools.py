"""``router_image`` — AgyRoute image generation lane as a Hermes Agent tool.

Calls ``POST {AGYROUTE_URL}/v1/images/generations`` using AgyRoute's three
sellable image combos (never a hardcoded vendor model):

* ``quality``  -> ``image/quality``  (flagship quality across connected providers)
* ``nanobana`` -> ``image/nanobana`` (Nano Banana 2+ / Gemini 3+ Image — great for banners, Vietnamese text, infographics)
* ``gpt``      -> ``image/gpt``      (GPT Image 2 / 2.5 Flare / Sunburst — great for complex layouts and long prompts)

Handlers return JSON strings and never raise into the agent loop.
"""

from __future__ import annotations

import base64
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .client import RouterClient, RouterError
from .config import RouterConfig, load_config

TOOLSET = "router_image"

COMBO_PRESETS: Dict[str, str] = {
    "quality": "image/quality",
    "nanobana": "image/nanobana",
    "gpt": "image/gpt",
    "image/quality": "image/quality",
    "image/nanobana": "image/nanobana",
    "image/gpt": "image/gpt",
}

IMAGE_SCHEMA: Dict[str, Any] = {
    "name": "router_image",
    "description": (
        "Generate an image through AgyRoute (/v1/images/generations). "
        "Choose a combo preset: 'quality' (image/quality — flagship default), "
        "'nanobana' (image/nanobana — Nano Banana 2+ / Gemini 3+ Image, strong for banners & Vietnamese text), "
        "or 'gpt' (image/gpt — GPT Image 2 / 2.5, strong for complex multi-element prompts). "
        "Use this to CREATE images; use router_vision to READ images."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "prompt": {
                "type": "string",
                "description": "Detailed description of the image to generate.",
            },
            "combo": {
                "type": "string",
                "enum": ["quality", "nanobana", "gpt", "image/quality", "image/nanobana", "image/gpt"],
                "description": "Image combo preset. Defaults to AGYROUTE_IMAGE_MODEL (image/quality).",
            },
            "size": {
                "type": "string",
                "description": "Optional output dimensions, e.g. '1024x1024', '1536x1024', '1024x1536'.",
            },
            "quality": {
                "type": "string",
                "description": "Optional quality hint forwarded to the gateway (e.g. 'high', 'medium', 'standard').",
            },
            "n": {
                "type": "integer",
                "description": "Number of images to generate (1-4, default 1).",
            },
            "output_path": {
                "type": "string",
                "description": "Optional local file path to save the generated image when the gateway returns base64 data.",
            },
        },
        "required": ["prompt"],
    },
}


def _error(code: str, message: str) -> str:
    return json.dumps({"success": False, "error_code": code, "error": message}, ensure_ascii=False)


def _resolve_combo(raw: Any, default_model: str) -> Optional[str]:
    if raw is None or not str(raw).strip():
        return default_model
    key = str(raw).strip().lower()
    return COMBO_PRESETS.get(key)


def _save_b64_image(b64_data: str, output_path: Optional[str], image_dir: Optional[str], index: int) -> str:
    raw_bytes = base64.b64decode(b64_data)
    if output_path:
        target = Path(os.path.expanduser(output_path))
        if index > 0:
            target = target.with_name(f"{target.stem}_{index + 1}{target.suffix or '.png'}")
        target.parent.mkdir(parents=True, exist_ok=True)
    else:
        directory = Path(os.path.expanduser(image_dir)) if image_dir else Path(tempfile.gettempdir()) / "agyroute-images"
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"agyroute_{int(time.time() * 1000)}_{index + 1}.png"
    target.write_bytes(raw_bytes)
    return str(target)


def handle_image(args: Dict[str, Any], **_: Any) -> str:
    try:
        args = args if isinstance(args, dict) else {}
        cfg: RouterConfig = load_config()
        if not cfg.configured or not cfg.base_url:
            return _error("not_configured", "AGYROUTE_URL is not set")

        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return _error("bad_request", "a prompt is required")

        model = _resolve_combo(args.get("combo"), cfg.image_model)
        if not model:
            return _error(
                "bad_request",
                "unsupported combo; use 'quality' (image/quality), 'nanobana' (image/nanobana), or 'gpt' (image/gpt)",
            )

        body: Dict[str, Any] = {"model": model, "prompt": prompt}
        size = str(args.get("size") or "").strip()
        if size:
            body["size"] = size
        quality = str(args.get("quality") or "").strip()
        if quality:
            body["quality"] = quality
        raw_n = args.get("n")
        if raw_n is not None:
            try:
                n = max(1, min(int(raw_n), 4))
                body["n"] = n
            except (TypeError, ValueError):
                return _error("bad_request", "n must be an integer between 1 and 4")

        client = RouterClient(cfg.base_url, cfg.api_key)
        try:
            payload = client.post("/images/generations", body, cfg.image_timeout_s)
        except RouterError as exc:
            code = f"http_{exc.status}" if exc.status else "upstream_error"
            return _error(code, str(exc))

        items = payload.get("data")
        if not isinstance(items, list) or not items:
            return _error("empty_response", "AgyRoute image generation returned no images")

        output_path = str(args.get("output_path") or "").strip() or None
        images: List[Dict[str, Any]] = []
        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            entry: Dict[str, Any] = {}
            if item.get("url"):
                entry["url"] = str(item["url"])
            if item.get("b64_json"):
                entry["path"] = _save_b64_image(str(item["b64_json"]), output_path, cfg.image_dir, idx)
            if item.get("revised_prompt"):
                entry["revised_prompt"] = str(item["revised_prompt"])
            if entry:
                images.append(entry)

        if not images:
            return _error("empty_response", "AgyRoute image generation returned no usable image url or b64_json")

        result: Dict[str, Any] = {
            "success": True,
            "model": str(payload.get("model") or model),
            "combo": model,
            "images": images,
        }
        # Convenience top-level fields for single-image callers
        if images[0].get("url"):
            result["url"] = images[0]["url"]
        if images[0].get("path"):
            result["path"] = images[0]["path"]
        return json.dumps(result, ensure_ascii=False)
    except Exception:
        return _error("internal", "the image generation tool failed unexpectedly")


def _available() -> bool:
    return load_config().configured


def register(ctx: Any) -> None:
    register_tool = getattr(ctx, "register_tool", None)
    if not callable(register_tool):
        return
    register_tool(
        name=IMAGE_SCHEMA["name"],
        toolset=TOOLSET,
        schema=IMAGE_SCHEMA,
        handler=handle_image,
        check_fn=_available,
        requires_env=["AGYROUTE_URL"],
        is_async=False,
        emoji="🎨",
    )
