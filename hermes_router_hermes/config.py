"""Configuration for the AgyRoute plugin.

Everything is environment driven on purpose:

* ``is_available()`` must answer without touching the network, and
* a plugin must not invent a second config file that the operator then has to
  keep in sync with the gateway's own ``.env``.

Canonical environment variables (legacy ``HERMES_ROUTER_*`` spellings continue
to work as fallbacks so existing installs do not break):

    AGYROUTE_URL             base URL of AgyRoute (e.g. https://api.agyroute.dev)
    AGYROUTE_BASE_URL        same value, under the name Hermes uses for a
                             user base-URL override
    AGYROUTE_KEY             AgyRoute API key (Dashboard -> Keys)
    AGYROUTE_SEARCH_MODEL    model/provider for POST /v1/search   (default auto)
    AGYROUTE_FETCH_MODEL     model/provider for POST /v1/web/fetch (default auto)
    AGYROUTE_SEARCH_TIMEOUT_S  seconds, default 30
    AGYROUTE_FETCH_TIMEOUT_S   seconds, default 110
    AGYROUTE_MAX_CHARACTERS    hard cap for extracted text (0 = router default)
    AGYROUTE_OCR_MODEL         combo for router_ocr   (default combo/ocr)
    AGYROUTE_VISION_MODEL      combo for router_vision (default combo/vision)
    AGYROUTE_IMAGE_MODEL       default combo for router_image (default image/quality)
    AGYROUTE_IMAGE_TIMEOUT_S   seconds for image generation (default 120)
    AGYROUTE_IMAGE_DIR         optional directory to save generated PNGs
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

DEFAULT_SEARCH_MODEL = "auto"
DEFAULT_FETCH_MODEL = "auto"
DEFAULT_SEARCH_TIMEOUT_S = 30.0
# Hermes' own web.extract_timeout defaults to 120s. Staying just under it means
# a slow page fails HERE, with a per-URL error document, instead of the whole
# tool call being cut off by the wrapper.
DEFAULT_FETCH_TIMEOUT_S = 110.0
# Image lanes: OCR extracts text verbatim on /v1/documents/parse (dedicated
# engines), the analysis lane interprets on the chat lane. The router cuts a
# request off at 75s, so a longer client timeout never waits for nothing.
DEFAULT_OCR_MODEL = "combo/ocr"
DEFAULT_VISION_MODEL = "combo/vision"
# OCR consent for /v1/documents/parse: "local" = on-machine engines only
# (the image never leaves the host), "allow" also permits hosted OCR upstreams.
DEFAULT_OCR_MODE = "allow"
# Cheap chat combo that applies router_ocr's optional ``instructions`` to the text.
DEFAULT_AUX_MODEL = "agent/aux"
DEFAULT_VISION_TIMEOUT_S = 90.0
DEFAULT_VISION_MAX_BYTES = 8 * 1024 * 1024
# Image generation lane (/v1/images/generations):
DEFAULT_IMAGE_MODEL = "image/quality"
DEFAULT_IMAGE_TIMEOUT_S = 120.0


def _env(*names: str) -> Optional[str]:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def _env_float(names: tuple[str, ...], default: float) -> float:
    raw = _env(*names)
    if raw is None:
        return default
    try:
        parsed = float(raw)
    except ValueError:
        return default
    return parsed if parsed > 0 else default


def _env_int(*names: str) -> Optional[int]:
    raw = _env(*names)
    if raw is None:
        return None
    try:
        return int(float(raw))
    except ValueError:
        return None


def normalize_base_url(raw: Optional[str]) -> Optional[str]:
    """Return ``<base>/v1`` for whatever spelling the operator used.

    ``https://api.agyroute.dev``, ``https://api.agyroute.dev/`` and
    ``https://api.agyroute.dev/v1`` all mean the same API root.
    """
    if not raw:
        return None
    base = raw.strip().rstrip("/")
    if not base:
        return None
    if not base.startswith("http://") and not base.startswith("https://"):
        base = "http://" + base
    if base.endswith("/v1"):
        return base
    return base + "/v1"


@dataclass(frozen=True)
class RouterConfig:
    base_url: Optional[str]
    api_key: Optional[str]
    search_model: str
    fetch_model: str
    search_timeout_s: float
    fetch_timeout_s: float
    max_characters: Optional[int]
    ocr_model: str = DEFAULT_OCR_MODEL
    vision_model: str = DEFAULT_VISION_MODEL
    vision_timeout_s: float = DEFAULT_VISION_TIMEOUT_S
    vision_max_bytes: int = DEFAULT_VISION_MAX_BYTES
    ocr_mode: str = DEFAULT_OCR_MODE
    aux_model: str = DEFAULT_AUX_MODEL
    image_model: str = DEFAULT_IMAGE_MODEL
    image_timeout_s: float = DEFAULT_IMAGE_TIMEOUT_S
    image_dir: Optional[str] = None

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def endpoints(self) -> dict:
        base = self.base_url or ""
        return {
            "search": base + "/search",
            "fetch": base + "/web/fetch",
            "images": base + "/images/generations",
            "documents": base + "/documents/parse",
        }


def load_config() -> RouterConfig:
    return RouterConfig(
        base_url=normalize_base_url(
            _env("AGYROUTE_URL", "AGYROUTE_BASE_URL", "HERMES_ROUTER_URL", "HERMES_ROUTER_BASE_URL")
        ),
        api_key=_env("AGYROUTE_KEY", "HERMES_ROUTER_KEY"),
        search_model=_env("AGYROUTE_SEARCH_MODEL", "HERMES_ROUTER_SEARCH_MODEL") or DEFAULT_SEARCH_MODEL,
        fetch_model=_env("AGYROUTE_FETCH_MODEL", "HERMES_ROUTER_FETCH_MODEL") or DEFAULT_FETCH_MODEL,
        search_timeout_s=_env_float(("AGYROUTE_SEARCH_TIMEOUT_S", "HERMES_ROUTER_SEARCH_TIMEOUT_S"), DEFAULT_SEARCH_TIMEOUT_S),
        fetch_timeout_s=_env_float(("AGYROUTE_FETCH_TIMEOUT_S", "HERMES_ROUTER_FETCH_TIMEOUT_S"), DEFAULT_FETCH_TIMEOUT_S),
        max_characters=_env_int("AGYROUTE_MAX_CHARACTERS", "HERMES_ROUTER_MAX_CHARACTERS"),
        ocr_model=_env("AGYROUTE_OCR_MODEL", "HERMES_ROUTER_OCR_MODEL") or DEFAULT_OCR_MODEL,
        vision_model=_env("AGYROUTE_VISION_MODEL", "HERMES_ROUTER_VISION_MODEL") or DEFAULT_VISION_MODEL,
        vision_timeout_s=_env_float(("AGYROUTE_VISION_TIMEOUT_S", "HERMES_ROUTER_VISION_TIMEOUT_S"), DEFAULT_VISION_TIMEOUT_S),
        vision_max_bytes=_env_int("AGYROUTE_VISION_MAX_BYTES", "HERMES_ROUTER_VISION_MAX_BYTES") or DEFAULT_VISION_MAX_BYTES,
        ocr_mode=_env("AGYROUTE_OCR_MODE", "HERMES_ROUTER_OCR_MODE") or DEFAULT_OCR_MODE,
        aux_model=_env("AGYROUTE_AUX_MODEL", "HERMES_ROUTER_AUX_MODEL") or DEFAULT_AUX_MODEL,
        image_model=_env("AGYROUTE_IMAGE_MODEL", "HERMES_ROUTER_IMAGE_MODEL") or DEFAULT_IMAGE_MODEL,
        image_timeout_s=_env_float(("AGYROUTE_IMAGE_TIMEOUT_S", "HERMES_ROUTER_IMAGE_TIMEOUT_S"), DEFAULT_IMAGE_TIMEOUT_S),
        image_dir=_env("AGYROUTE_IMAGE_DIR", "HERMES_ROUTER_IMAGE_DIR"),
    )
