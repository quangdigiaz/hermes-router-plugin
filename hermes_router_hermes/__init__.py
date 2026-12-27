"""AgyRoute plugin for Hermes Agent — ONE install for inference, web, OCR, vision & image generation.

One manifest (``kind: backend``) wires all surfaces against the same
``AGYROUTE_URL`` + ``AGYROUTE_KEY`` pair (legacy ``HERMES_ROUTER_URL`` /
``HERMES_ROUTER_KEY`` remain supported as fallbacks):

* inference (``--provider agyroute``, aliases ``hermes-router`` / ``hermesrouter``)
* ``web_search`` / ``web_extract`` (``POST /v1/search``, ``POST /v1/web/fetch``)
* ``router_ocr`` (``POST /v1/documents/parse``, default ``combo/ocr``)
* ``router_vision`` (``POST /v1/chat/completions``, default ``combo/vision``)
* ``router_image`` (``POST /v1/images/generations``, default ``image/quality``; supports ``image/nanobana``, ``image/gpt``)
"""

from __future__ import annotations

import argparse
import sys
from typing import Any, Dict, List, Optional

from . import image_tools, model_profile, vision_tools
from .config import load_config, normalize_base_url
from .provider import PROVIDER_NAME, STANDALONE, AgyRouteWebProvider, HermesRouterWebProvider

__version__ = "0.3.2"

__all__ = [
    "register",
    "AgyRouteWebProvider",
    "HermesRouterWebProvider",
    "PROVIDER_NAME",
    "model_profile",
    "vision_tools",
    "image_tools",
    "__version__",
]

CLI_NAME = PROVIDER_NAME
SLASH_NAME = f"{PROVIDER_NAME}-status"


def _log(level: str, message: str) -> None:
    stream = sys.stderr if level in ("warn", "error") else sys.stdout
    print(f"[{PROVIDER_NAME}][{level}] {message}", file=stream)


def model_checks(live: bool = False, inside_hermes: Optional[bool] = None) -> List[Dict[str, Any]]:
    if inside_hermes is None:
        inside_hermes = not STANDALONE
    status = model_profile.model_status()
    registered = status["registry_importable"]
    checks: List[Dict[str, Any]] = [
        {
            "name": "model",
            "ok": bool(status["base_url"]) and (registered or not inside_hermes),
            "detail": (
                f"{status['name']} -> {status['base_url']}"
                + ("" if registered else " (no provider registry in this process)")
            ),
        }
    ]
    if not live:
        ids, source = model_profile.catalog_ids(live=False)
        checks.append(
            {
                "name": "catalog",
                "ok": True,
                "detail": (
                    f"{len(ids)} curated ids ({source}): {', '.join(ids[:4])}"
                    if ids
                    else "no AGYROUTE_MODELS — Hermes reads the live catalogue from AgyRoute"
                ),
            }
        )
        return checks

    ids, source = model_profile.catalog_ids(live=True)
    combos = [i for i in ids if model_profile.is_combo(i)]
    checks.append(
        {
            "name": "catalog",
            "ok": bool(ids),
            "detail": (
                f"{len(ids)} ids live — {len(ids) - len(combos)} provider/model, {len(combos)} combos: "
                f"{', '.join(ids[:4])}"
                if ids
                else f"GET /v1/models returned nothing ({source}) — check AGYROUTE_URL / AGYROUTE_KEY"
            ),
        }
    )
    return checks


def _print_model_status() -> int:
    status = model_profile.model_status()
    _log("info", f"inference    {status['name']}  (aliases: {', '.join(status['aliases']) or '—'})")
    _log("info", f"base url     {status['base_url']}")
    _log("info", f"catalogue    {status['models_url']}")
    _log("info", f"auth         {status['auth']}   api mode {status['api_mode']}   vision {status['supports_vision']}")
    if not status["registry_importable"]:
        _log("warn", "loaded outside Hermes — no provider registry to register into")
    _log("info", "use it       hermes chat -q \"...\" --provider " + status["name"] + " -m <combo>")
    return 0


def _cli_setup(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "args",
        nargs=argparse.REMAINDER,
        help="status | setup | doctor [--live] | model [--live] | search <query> | fetch <url> [--format markdown]",
    )


def _argv(args: Any) -> List[str]:
    if args is None:
        return []
    if isinstance(args, str):
        return args.split()
    remainder = getattr(args, "args", None)
    if remainder is not None:
        return [str(item) for item in remainder]
    try:
        return [str(item) for item in args]
    except TypeError:
        return [str(args)]


def _print_status(provider: HermesRouterWebProvider) -> None:
    status = provider.status()
    cfg = provider.config
    _log("info", f"backend      {status['provider']}")
    _log("info", f"base url     {status['base_url'] or '(unset: export AGYROUTE_URL=https://api.agyroute.dev)'}")
    _log("info", f"auth         {status['auth']}")
    _log("info", f"search model {status['search_model']}   fetch model {status['fetch_model']}")
    _log("info", f"media tools  ocr={cfg.ocr_model}   vision={cfg.vision_model}   image={cfg.image_model}")
    _log("info", f"timeouts     search {status['search_timeout_s']}s   fetch {status['fetch_timeout_s']}s   image {cfg.image_timeout_s}s")
    model = model_profile.model_status()
    _log("info", f"inference    {model['name']} @ {model['catalogue_url']} (auth {model['auth']})")
    _log("info", "wire it up   hermes config set web.search_backend " + PROVIDER_NAME)
    _log("info", "             hermes config set web.extract_backend " + PROVIDER_NAME)
    _log("info", "             hermes config set model.provider " + model["name"])


def _print_doctor(report: dict) -> None:
    for check in report["checks"]:
        mark = "ok  " if check.get("ok") else "FAIL"
        _log("info", f"{mark} {check['name']:<10} {check.get('detail')}")
    if report.get("hint"):
        _log("info", report["hint"])
    if not report.get("ok"):
        _log("error", "doctor found a failing check")


def _merged_doctor(provider: HermesRouterWebProvider, live: bool = False) -> Dict[str, Any]:
    report = provider.doctor(live=live)
    report["checks"].extend(model_checks(live=live and provider.is_available(), inside_hermes=not STANDALONE))
    report.setdefault("status", {})["model"] = model_profile.model_status()
    report["ok"] = all(check["ok"] for check in report["checks"])
    if not live and report.get("hint"):
        report["hint"] = "pass --live to run one real search, one real fetch and one real catalogue fetch"
    return report


def _dispatch_cli(args: Any) -> int:
    """Handler for ``hermes agyroute <subcommand>``."""
    provider = HermesRouterWebProvider()
    argv = _argv(args)
    command = argv[0] if argv else "status"

    if command in ("status", ""):
        _print_status(provider)
        return 0 if provider.is_available() else 1

    if command == "setup":
        url = next((a for a in argv[1:] if a.startswith("http")), None)
        if url:
            _log("info", f"export AGYROUTE_URL={url}")
        else:
            _log("info", "export AGYROUTE_URL=https://api.agyroute.dev")
        _log("info", "one URL + one key serve inference, web_search, web_extract, OCR, vision and image generation")
        _log("info", "then, only if you want AgyRoute pinned (Hermes auto-detects otherwise):")
        _log("info", "  hermes config set web.search_backend " + PROVIDER_NAME)
        _log("info", "  hermes config set web.extract_backend " + PROVIDER_NAME)
        _log("info", "  hermes config set model.provider " + model_profile.PROVIDER_NAME)
        return 0

    if command == "doctor":
        report = _merged_doctor(provider, live="--live" in argv)
        _print_doctor(report)
        return 0 if report.get("ok") else 1

    if command == "model":
        code = _print_model_status()
        ids, source = model_profile.catalog_ids(live="--live" in argv)
        _log("info", f"catalogue    {len(ids)} ids ({source})")
        for model_id in ids[:10]:
            kind = "combo" if model_profile.is_combo(model_id) else "model"
            _log("info", f"  {model_id}  [{kind}]")
        return code

    if command == "search":
        query = " ".join(a for a in argv[1:] if not a.startswith("--"))
        if not query:
            _log("error", "usage: hermes agyroute search \"<query>\"")
            return 2
        result = provider.search(query, limit=5)
        if not result.get("success"):
            _log("error", result.get("error", "search failed"))
            return 1
        for item in result["data"]["web"]:
            _log("info", f"{item['position']}. {item['title']}\n    {item['url']}\n    {item['description'][:160]}")
        return 0

    if command == "fetch":
        target = next((a for a in argv[1:] if not a.startswith("--")), None)
        if not target:
            _log("error", "usage: hermes agyroute fetch <url> [--format markdown]")
            return 2
        fmt = "markdown"
        if "--format" in argv:
            index = argv.index("--format")
            if index + 1 < len(argv):
                fmt = argv[index + 1]
        result = provider.extract([target], format=fmt)
        document = (result.get("data") or [{}])[0]
        if document.get("error"):
            _log("error", f"{document['url']}: {document['error']}")
            return 1
        _log("info", f"{document.get('title') or document['url']} — {len(document.get('content') or '')} chars")
        return 0

    _log("error", f"unknown subcommand '{command}' (status | setup | doctor [--live] | model [--live] | search | fetch)")
    return 2


def _status_slash(raw_args: Any) -> str:
    provider = HermesRouterWebProvider()
    live = "live" in str(raw_args or "").lower()
    if live:
        report = _merged_doctor(provider, live=True)
        lines = [f"agyroute: {'ok' if report.get('ok') else 'FAILING'}"]
        lines += [f"  {'ok' if c.get('ok') else 'FAIL'} {c['name']}: {c.get('detail')}" for c in report["checks"]]
        return "\n".join(lines)
    status = provider.status()
    cfg = provider.config
    model = model_profile.model_status()
    return (
        "agyroute (inference + web search + fetch + OCR/vision/image)\n"
        f"  base url: {status['base_url'] or '(unset — export AGYROUTE_URL=https://api.agyroute.dev)'}\n"
        f"  web:      search {status['search_model']}   fetch {status['fetch_model']}   auth {status['auth']}\n"
        f"  media:    ocr {cfg.ocr_model}   vision {cfg.vision_model}   image {cfg.image_model}\n"
        f"  model:    {model['name']} @ {model['catalogue_url']}   auth {model['auth']}\n"
        "  pass 'live' to run one real search, one real fetch and one catalogue fetch"
    )


def _register_optional_surfaces(ctx: Any) -> None:
    register_cli = getattr(ctx, "register_cli_command", None)
    register_command = getattr(ctx, "register_command", None)
    if callable(register_cli):
        try:
            register_cli(
                name=CLI_NAME,
                help="Configure and diagnose AgyRoute (inference + web search + fetch + media tools)",
                setup_fn=_cli_setup,
                handler_fn=_dispatch_cli,
                description="Route Hermes inference, web_search, web_extract, OCR, vision and image generation through AgyRoute.",
            )
        except Exception as exc:  # pragma: no cover - host API variance
            _log("warn", f"CLI surface not registered: {exc}")
    if callable(register_command):
        try:
            register_command(
                name=SLASH_NAME,
                handler=_status_slash,
                description="Show AgyRoute status for all surfaces; add 'live' to test them.",
                args_hint="[live]",
            )
        except Exception as exc:  # pragma: no cover - host API variance
            _log("warn", f"slash command not registered: {exc}")


def register(ctx: Any) -> None:
    """Plugin entry point — called once at load time."""
    provider = HermesRouterWebProvider()
    ctx.register_web_search_provider(provider)
    _register_optional_surfaces(ctx)
    try:
        vision_tools.register(ctx)  # router_ocr + router_vision
    except Exception as exc:  # pragma: no cover - host API variance
        _log("warn", f"vision tools not registered: {exc}")
    try:
        image_tools.register(ctx)  # router_image (/v1/images/generations)
    except Exception as exc:  # pragma: no cover - host API variance
        _log("warn", f"image tool not registered: {exc}")

    model_profile.register(ctx)
    if not model_profile.model_registration_available():
        _log("warn", "no Hermes provider registry — inference surface not registered in this process")

    if STANDALONE:
        _log("warn", "loaded without Hermes' web_search_provider ABC — provider registered on a stand-in base class")
    elif not provider.is_available():
        _log("warn", "registered, but AGYROUTE_URL is unset so inference, web_search and web_extract will skip it")

    register_config = getattr(ctx, "register_config", None)
    if callable(register_config):  # pragma: no cover - optional host surface
        try:
            config = load_config()
            register_config(
                {
                    "agyroute": {
                        "base_url_env": "AGYROUTE_URL",
                        "api_key_env": "AGYROUTE_KEY",
                        "search_model": config.search_model,
                        "fetch_model": config.fetch_model,
                        "image_model": config.image_model,
                        "model_provider": model_profile.PROVIDER_NAME,
                    }
                }
            )
        except Exception as exc:  # pragma: no cover - host API variance
            _log("warn", f"config surface not registered: {exc}")


def resolve_base_url(raw: Optional[str]) -> Optional[str]:
    """Exposed for the CLI and tests: one spelling rule for the base URL."""
    return normalize_base_url(raw)
