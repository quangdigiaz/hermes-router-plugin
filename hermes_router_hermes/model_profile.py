"""AgyRoute as a Hermes Agent **model provider** — part of the merged plugin.

Declared the way bundled providers and community plugins are declared: one
`ProviderProfile` registered at module level, and Hermes wires everything else
from it — the `--provider agyroute` flag and aliases, the `/model` picker,
`hermes doctor`, `hermes setup`, URL reverse-mapping, the auxiliary client and
runtime resolution. No edits to the Hermes repo.

It is also a self-contained drop-in for Hermes' own model-provider discovery
path (``$HERMES_HOME/plugins/model-providers/agyroute/__init__.py``):

    cp hermes_router_hermes/model_profile.py \\
       "$HERMES_HOME/plugins/model-providers/agyroute/__init__.py"

Which is why this file imports NOTHING from its own package — only stdlib and
``providers``. ``tests/test_merged_plugin.py`` pins that contract.

    AGYROUTE_URL / AGYROUTE_BASE_URL       base URL (default: https://api.agyroute.dev/v1)
    AGYROUTE_KEY                           API key
    AGYROUTE_AUX_MODEL                     optional cheap combo for aux tasks (e.g. agent/aux)
    AGYROUTE_MODELS                        optional comma-separated fallback ids

Legacy ``HERMES_ROUTER_*`` env vars remain supported as fallbacks.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

PROVIDER_NAME = "agyroute"
DEFAULT_BASE_URL = "https://api.agyroute.dev/v1"
CATALOG_TIMEOUT_S = 8.0

# How /v1/models marks a combo. Most combo ids contain a slash (agent/master,
# family/gpt), so "has a slash" says nothing about provider/model vs combo.
COMBO_OWNERS = frozenset({"combo", "auto-router"})
# Fallback for ids with no `owned_by` (AGYROUTE_MODELS, older gateways).
COMBO_PREFIXES = ("agent/", "combo/", "embed/", "family/", "image/", "seo/", "vision/")
_owners: Dict[str, str] = {}  # id -> owned_by, from the last live catalogue

try:  # inside Hermes
    from providers import register_provider as _register_provider
    from providers.base import ProviderProfile as _ProviderProfile

    STANDALONE = False
except Exception:  # pragma: no cover - exercised only outside Hermes
    _register_provider = None

    @dataclass
    class _ProviderProfile:  # type: ignore[no-redef]
        """Stand-in mirroring the documented ProviderProfile fields."""

        name: str
        aliases: Tuple[str, ...] = ()
        display_name: Optional[str] = None
        description: Optional[str] = None
        signup_url: Optional[str] = None
        env_vars: Tuple[str, ...] = ()
        base_url: Optional[str] = None
        models_url: Optional[str] = None
        auth_type: str = "api_key"
        api_mode: str = "chat_completions"
        default_aux_model: Optional[str] = None
        fallback_models: Tuple[str, ...] = field(default_factory=tuple)
        supports_vision: bool = False

        def fetch_models(self, *, api_key=None, base_url=None, timeout=CATALOG_TIMEOUT_S):
            return None

    STANDALONE = True


def _env(*names: str) -> Optional[str]:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def normalize_base_url(raw: Optional[str]) -> str:
    """One spelling rule for the gateway root: `<base>/v1`, defaulting to AgyRoute."""
    base = (raw or "").strip()
    if not base:
        return DEFAULT_BASE_URL
    base = base.rstrip("/")
    if not base.startswith("http://") and not base.startswith("https://"):
        base = "http://" + base
    return base if base.endswith("/v1") else base + "/v1"


def resolve_base_url() -> str:
    return normalize_base_url(
        _env("AGYROUTE_BASE_URL", "AGYROUTE_URL", "HERMES_ROUTER_BASE_URL", "HERMES_ROUTER_URL")
    )


def resolve_fallback_models() -> Tuple[str, ...]:
    raw = _env("AGYROUTE_MODELS", "HERMES_ROUTER_MODELS")
    if not raw:
        return ()
    seen: List[str] = []
    for item in raw.split(","):
        model = item.strip()
        if model and model not in seen:
            seen.append(model)
    return tuple(seen)


def _catalog_url(base_url: str, models_url: Optional[str] = None) -> str:
    """`{base}/models` for either spelling of the base URL."""
    if models_url:
        return models_url
    base = base_url.rstrip("/")
    return base + "/models" if base.endswith("/v1") else base + "/v1/models"


def parse_catalog(payload: Any) -> List[str]:
    """Model ids out of the gateway's OpenAI-style list."""
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = payload.get("data") or payload.get("models") or payload.get("results") or []
    else:
        return []
    if not isinstance(items, list):
        return []
    ids: List[str] = []
    for item in items:
        if isinstance(item, str):
            model_id = item.strip()
        elif isinstance(item, dict):
            model_id = str(item.get("id") or item.get("name") or "").strip()
        else:
            continue
        if model_id and model_id not in ids:
            ids.append(model_id)
    return ids


def catalog_owners(payload: Any) -> Dict[str, str]:
    """`{id: owned_by}` for the catalogue items that carry an owner."""
    items = payload.get("data") or payload.get("models") or [] if isinstance(payload, dict) else payload
    owners: Dict[str, str] = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and isinstance(item.get("owned_by"), str):
            owners[str(item.get("id") or item.get("name") or "").strip()] = item["owned_by"]
    return owners


def is_combo(model_id: str) -> bool:
    """Is this id a combo? The gateway's own answer first, the id shape second."""
    owner = _owners.get(model_id)
    if owner:
        return owner in COMBO_OWNERS
    return "/" not in model_id or model_id.startswith(COMBO_PREFIXES)


class HermesRouterProfile(_ProviderProfile):
    """The profile Hermes registers; only the catalogue fetch is overridden."""

    def fetch_models(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = CATALOG_TIMEOUT_S,
    ) -> Optional[List[str]]:
        url = _catalog_url(base_url or self.base_url or DEFAULT_BASE_URL, self.models_url if not base_url else None)
        headers = {"accept": "application/json"}
        key = api_key or _env("AGYROUTE_KEY", "HERMES_ROUTER_KEY")
        if key:
            headers["authorization"] = "Bearer " + key
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8", "replace") or "null")
        except urllib.error.HTTPError as exc:
            exc.close()
            return None
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
            return None
        ids = parse_catalog(payload)
        _owners.clear()
        _owners.update(catalog_owners(payload))
        return ids or None


AgyRouteProfile = HermesRouterProfile


def build_profile() -> HermesRouterProfile:
    base_url = resolve_base_url()
    return HermesRouterProfile(
        name=PROVIDER_NAME,
        aliases=("hermes-router", "hermesrouter", "hermes_router"),
        display_name="AgyRoute",
        description="AgyRoute multi-provider AI gateway — task-based combos (agent, SEO, vision, image) with auto fail-over",
        signup_url="https://agyroute.dev",
        env_vars=("AGYROUTE_KEY", "AGYROUTE_BASE_URL"),
        base_url=base_url,
        models_url=base_url + "/models",
        auth_type="api_key",
        api_mode="chat_completions",
        default_aux_model=_env("AGYROUTE_AUX_MODEL", "HERMES_ROUTER_AUX_MODEL"),
        fallback_models=resolve_fallback_models(),
        supports_vision=True,
    )


PROFILE = build_profile()

if _register_provider is not None:
    _register_provider(PROFILE)


def model_registration_available() -> bool:
    return _register_provider is not None


def model_status() -> dict:
    """Everything the CLI/doctor prints about the inference surface. Offline."""
    return {
        "name": PROFILE.name,
        "aliases": list(PROFILE.aliases or ()),
        "base_url": PROFILE.base_url,
        "models_url": PROFILE.models_url,
        "catalogue_url": _catalog_url(PROFILE.base_url or DEFAULT_BASE_URL, None),
        "auth": "api_key" if _env("AGYROUTE_KEY", "HERMES_ROUTER_KEY") else "none",
        "api_mode": PROFILE.api_mode,
        "supports_vision": bool(PROFILE.supports_vision),
        "default_aux_model": PROFILE.default_aux_model,
        "fallback_models": list(PROFILE.fallback_models or ()),
        "registry_importable": model_registration_available(),
    }


def catalog_ids(live: bool = False, timeout: float = CATALOG_TIMEOUT_S) -> tuple:
    if live:
        fetched = PROFILE.fetch_models(timeout=timeout)
        if fetched:
            return list(fetched), "live"
        return list(PROFILE.fallback_models or ()), "fallback"
    curated = list(PROFILE.fallback_models or ())
    return curated, ("fallback" if curated else "unset")


def register(ctx: Any = None) -> None:
    if _register_provider is None:
        return
    _register_provider(PROFILE)
