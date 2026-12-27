# AgyRoute Plugin for Hermes Agent — Install & Configure Playbook

One install wires all Hermes Agent surfaces to **AgyRoute** (`https://api.agyroute.dev`):
- **Inference**: `agyroute` model provider (aliases: `hermes-router`, `hermesrouter`, `hermes_router`)
- **Web**: `web_search` (`POST /v1/search`) and `web_extract` (`POST /v1/web/fetch`)
- **Media Tools**: `router_ocr` (`POST /v1/documents/parse`), `router_vision` (`POST /v1/chat/completions`), and **`router_image`** (`POST /v1/images/generations`)

Plugin source lives in this repository. Human guides: [`HUONG-DAN.md`](../HUONG-DAN.md) (Vietnamese) and [`README.md`](../README.md) (English).

---

## 0. Non-negotiable rules

1. **AgyRoute key ≠ upstream provider key.** Only an AgyRoute API key (Dashboard → Keys) is ever needed. Never ask for or touch upstream vendor keys.
2. **Credential hygiene.** Put `AGYROUTE_KEY` in `~/.hermes/.env` or the user's shell profile — never in tracked files or chat. Redact keys in reports (first 4 + last 4 chars).
3. **No billed calls without consent.** `doctor --live`, `model --live`, `search`, `fetch`, `router_image`, and `live_smoke.py` spend quota — ask first.
4. **Preserve unrelated config.** Only modify `agyroute`-owned entries in `config.yaml` / `.env`.
5. **Fail closed.** Report "configured" only when `hermes agyroute doctor` passes.

## 1. Preflight

1. Verify Hermes Agent is installed: `hermes --version`.
2. Verify AgyRoute is reachable: `curl -fsS https://api.agyroute.dev/api/health` → `{"ok":true}`.

## 2. Install

```sh
hermes plugins install quangdigiaz/hermes-router-plugin --enable
```

or via pip:

```sh
pip install "git+https://github.com/quangdigiaz/hermes-router-plugin"
```

## 3. Configure — one URL, one key

```sh
export AGYROUTE_URL="https://api.agyroute.dev"   # /v1 added automatically
export AGYROUTE_KEY="sk-..."                     # AgyRoute Dashboard -> Keys
```

*(Legacy `HERMES_ROUTER_URL` / `HERMES_ROUTER_KEY` remain supported as fallbacks.)*

Pin AgyRoute as default (optional — Hermes auto-detects web backends when unset):

```sh
hermes config set model.provider agyroute
hermes config set web.search_backend agyroute
hermes config set web.extract_backend agyroute
```

Enable media toolsets in `hermes tools` (then restart Hermes):
- `router_vision` → enables `router_ocr` + `router_vision`
- `router_image` → enables `router_image`

## 4. Combo Routing Contract (for agents & callers)

| Combo | Endpoint | Notes |
|---|---|---|
| `agent/workhorse`, `agent/master`, `agent/aux`, `agent/cron` | `POST /v1/chat/completions` | Core agent inference combos |
| `seo/vietnamese` | `POST /v1/chat/completions` | Vietnamese SEO (`gemini -> gpt -> claude`, `minQuality 0.72`) |
| `vision` (`combo/vision`) | `POST /v1/chat/completions` | Image **understanding** (`gemini -> deepseek -> qwen -> mimo -> gpt`, `minQuality 0.75`) |
| `ocr` (`combo/ocr`) | `POST /v1/documents/parse` | Verbatim OCR & PDF parsing (NOT `/v1/chat/completions`) |
| **`image/quality`**, **`image/nanobana`**, **`image/gpt`** | **`POST /v1/images/generations`** | Image **generation** (NOT `/v1/chat/completions`; `image/standard` is retired) |
| `embed/small`, `embed/large`, `agent/embedding` | `POST /v1/embeddings` | Embeddings |
| `auto` | `POST /v1/search`, `POST /v1/web/fetch` | Web search & markdown extraction |

**OCR rules**

- `router_ocr` lives in the `router_vision` toolset. It accepts a local image (PNG, JPEG, GIF, WebP, BMP, up to 8 MB) or an `https://` link to an image or PDF. It rejects a local PDF: send that to `/v1/documents/parse` as JSON (`file` = base64 or data URI, not a multipart upload).
- Direct API calls must set `"ocr": "allow"` or `"ocr": "local"` for scans; the API default `never` answers `document_needs_ocr`.
- The plugin defaults to `allow`, which may send the document to a hosted OCR engine. For ID cards or bank documents, set `AGYROUTE_OCR_MODE=local` first.
- `router_ocr` accepts `instructions`: it reads verbatim, then `AGYROUTE_AUX_MODEL` (default `agent/aux`) picks out what was asked. Read the result from `text`, the full reading from `full_text`, and check `instructions_applied`. Skipped in `local` mode.

## 5. Verify

```sh
hermes agyroute status
hermes agyroute doctor
hermes agyroute doctor --live   # only with user consent
```

All checks (`config`, `model`, `catalog`, and `search`/`fetch` in live mode) must report `ok`.
