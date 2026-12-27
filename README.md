# AgyRoute — one Hermes Agent plugin for inference, web, OCR, vision & image generation

> Installing this on behalf of a user? See the step-by-step agent playbook in [`docs/HERMES_AGENT_PLUGIN.md`](docs/HERMES_AGENT_PLUGIN.md). Vietnamese guide: [`HUONG-DAN.md`](HUONG-DAN.md).

ONE install connects Hermes Agent to **[AgyRoute](https://agyroute.dev)** (`https://api.agyroute.dev`) — one URL, one API key, one usage ledger:

| Surface | How it is served |
|---|---|
| **inference** | `--provider agyroute` (aliases `hermes-router`, `hermesrouter`) — task-oriented combos (`agent/*`, `seo/vietnamese`, `vision`, …) with auto fail-over |
| `web_search` | `POST {AGYROUTE_URL}/v1/search` (`model: "auto"`) |
| `web_extract` | `POST {AGYROUTE_URL}/v1/web/fetch` (`model: "auto"`) — clean markdown |
| `router_ocr` | `POST {AGYROUTE_URL}/v1/documents/parse` (`combo/ocr`) — verbatim OCR & PDF parsing |
| `router_vision` | `POST {AGYROUTE_URL}/v1/chat/completions` (`combo/vision`) — image understanding |
| **`router_image`** | **`POST {AGYROUTE_URL}/v1/images/generations`** — image generation via **`image/quality`**, **`image/nanobana`**, **`image/gpt`** |

## Install & Configure

```bash
hermes plugins install quangdigiaz/hermes-router-plugin --enable
```

```bash
export AGYROUTE_URL="https://api.agyroute.dev"   # /v1 is added automatically
export AGYROUTE_KEY="sk-..."                     # Dashboard -> Keys
```

Legacy `HERMES_ROUTER_URL` / `HERMES_ROUTER_KEY` environment variables remain supported as fallbacks.

```bash
# Optional pinning
hermes config set model.provider agyroute
hermes config set web.search_backend agyroute
hermes config set web.extract_backend agyroute

# Diagnostics
hermes agyroute status
hermes agyroute doctor --live
hermes agyroute model --live
```

In-session slash command: `/agyroute-status [live]`.

## Upgrading from 0.2.x

The plugin was renamed from `hermes-router` to `agyroute`:

- `HERMES_ROUTER_URL` / `HERMES_ROUTER_KEY` and `model.provider hermes-router` keep working.
- **Web backends have no alias.** Run `hermes config set web.search_backend agyroute` and `hermes config set web.extract_backend agyroute` if you had pinned `hermes-router`.
- The CLI is now `hermes agyroute ...` and the slash command `/agyroute-status`.
- The default URL is now `https://api.agyroute.dev` instead of `http://localhost:20128`. **Self-hosted users must set `AGYROUTE_URL`** (or keep `HERMES_ROUTER_URL`).
- Remove the old `hermes-router` plugin so the two do not load together.

## Environment Variables

| Env var | Default | Meaning |
|---|---|---|
| `AGYROUTE_URL` | `https://api.agyroute.dev` | Gateway base URL (`/v1` optional) |
| `AGYROUTE_BASE_URL` | — | Hermes base-URL override slot (wins over `AGYROUTE_URL`) |
| `AGYROUTE_KEY` | none | Bearer API key for all surfaces |
| `AGYROUTE_AUX_MODEL` | unset | Cheap combo for aux tasks (e.g. `agent/aux`) |
| `AGYROUTE_MODELS` | unset | Comma-separated offline fallback ids |
| `AGYROUTE_SEARCH_MODEL` | `auto` | Model/combo for `/v1/search` |
| `AGYROUTE_FETCH_MODEL` | `auto` | Model/combo for `/v1/web/fetch` |
| `AGYROUTE_OCR_MODEL` | `combo/ocr` | Combo for `router_ocr` |
| `AGYROUTE_OCR_MODE` | `allow` | OCR consent: `allow` = hosted OCR engines may receive the document; `local` = on-machine engines on the gateway only |
| `AGYROUTE_VISION_MODEL` | `combo/vision` | Combo for `router_vision` |
| `AGYROUTE_VISION_TIMEOUT_S` | `90` | Timeout for `router_ocr` and `router_vision` (seconds) |
| `AGYROUTE_VISION_MAX_BYTES` | `8388608` | Largest local image `router_ocr` / `router_vision` will send (8 MB) |
| `AGYROUTE_IMAGE_MODEL` | `image/quality` | Default combo for `router_image` |
| `AGYROUTE_IMAGE_TIMEOUT_S` | `120` | Image generation timeout (seconds) |
| `AGYROUTE_IMAGE_DIR` | system temp dir | Default save directory for `b64_json` images |

## Calling Combos on AgyRoute

Base URL: `https://api.agyroute.dev/v1` · Auth: `Authorization: Bearer $AGYROUTE_KEY`

| Category | Combo ID | Endpoint | Best for |
|---|---|---|---|
| Agent | `agent/workhorse` | `POST /v1/chat/completions` | Daily coding & agent tasks |
| Agent | `agent/master` | `POST /v1/chat/completions` | Complex architecture & deep debugging |
| Agent | `agent/aux` | `POST /v1/chat/completions` | Compression, titles, fast summaries |
| Agent | `agent/cron` | `POST /v1/chat/completions` | Scheduled background jobs |
| Writing / SEO | `seo/vietnamese` | `POST /v1/chat/completions` | Vietnamese SEO writing (`gemini -> gpt -> claude`, `minQuality 0.72`) |
| Image Understanding | `vision` | `POST /v1/chat/completions` (or `router_vision`) | Photo/UI/chart analysis (`gemini -> deepseek -> qwen -> mimo -> gpt`, `minQuality 0.75`) |
| OCR / PDF | `ocr` | `POST /v1/documents/parse` (or `router_ocr`) | Verbatim text extraction from PDFs & scans |
| **Image Generation** | **`image/quality`** | **`POST /v1/images/generations`** (or `router_image`) | Flagship image quality with auto fail-over (default) |
| **Image Generation** | **`image/nanobana`** | **`POST /v1/images/generations`** (or `router_image`) | Nano Banana 2+ & Gemini 3+ Image (banners, infographics, Vietnamese typography) |
| **Image Generation** | **`image/gpt`** | **`POST /v1/images/generations`** (or `router_image`) | GPT Image 2 / 2.5 Flare & Sunburst (complex multi-element layouts) |
| Embedding | `embed/small`, `embed/large`, `agent/embedding` | `POST /v1/embeddings` | Vector search & agent RAG |
| Audio | `edge-tts/*` | `POST /v1/audio/speech` | Text-to-speech |

> Note: `image/standard` was retired on `2026-12-16`. Use `image/quality`, `image/nanobana`, or `image/gpt`.

### OCR & document parsing (`ocr`)

OCR has its own endpoint. **`ocr` does not work on `/v1/chat/completions`** (that returns `400`).

**Inside Hermes Agent:** enable the toolset **`router_vision`** in `hermes tools` (it contains both `router_ocr` and `router_vision`), restart Hermes, then ask for example *"read the text in ./receipt.jpg"*.

| Input to `router_ocr` | Supported |
|---|---|
| Local image (PNG, JPEG, GIF, WebP, BMP) | Yes, up to 8 MB |
| `https://` link to an image or a PDF | Yes, the gateway downloads it |
| Local PDF file | No: call the API below |

**Direct API call** (JSON body, up to 25 MB by default). `file` takes base64 or a data URI; use `url` instead for a public link:

```bash
printf '{"model":"ocr","ocr":"allow","filename":"invoice.pdf","file":"%s"}' "$(base64 < invoice.pdf | tr -d '\n')" \
  | curl -sS https://api.agyroute.dev/v1/documents/parse \
      -H "Authorization: Bearer $AGYROUTE_KEY" \
      -H "Content-Type: application/json" \
      -d @-
```

The text is returned in `content.text`. The `ocr` field controls consent:

| `ocr` | Meaning |
|---|---|
| `never` (API default) | No OCR. A scanned document fails with `document_needs_ocr` |
| `local` | On-machine OCR on the gateway only. Use for ID cards and bank documents |
| `allow` (plugin default) | Hosted OCR engines may also receive the document |

Set `AGYROUTE_OCR_MODE=local` to make `router_ocr` use `local`.

`router_ocr` also accepts `instructions`, for example "return only the total". It reads the document verbatim, then `AGYROUTE_AUX_MODEL` (default `agent/aux`) picks out what you asked for; that second step uses chat tokens. The answer has the result in `text` and the verbatim reading in `full_text`. If `instructions_applied` is `false`, `text` is the verbatim reading. With `AGYROUTE_OCR_MODE=local` this step is skipped, so the text never reaches a hosted model.

### Image Generation Examples (`POST /v1/images/generations`)

Image generation uses **`/v1/images/generations`** (NOT `/v1/chat/completions`):

```bash
curl -sS https://api.agyroute.dev/v1/images/generations \
  -H "Authorization: Bearer $AGYROUTE_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "image/quality",
    "prompt": "Minimalist studio photograph of a ceramic coffee cup on oak wood, soft morning light",
    "size": "1024x1024",
    "n": 1
  }'
```

Inside Hermes Agent (enable toolset `router_image` in `hermes tools`), the agent invokes `router_image`:
- `combo`: `"quality"` (`image/quality`), `"nanobana"` (`image/nanobana`), or `"gpt"` (`image/gpt`).
- `size`: `"1024x1024"`, `"1536x1024"`, `"1024x1536"`.
- `output_path`: optional local path; when the gateway returns `b64_json`, `router_image` decodes and writes the PNG automatically.

## Drop-in Escape Hatch (model provider only)

```bash
mkdir -p "$HERMES_HOME/plugins/model-providers/agyroute"
cp hermes_router_hermes/model_profile.py \
   "$HERMES_HOME/plugins/model-providers/agyroute/__init__.py"
```

## Tests

```bash
python tests/test_provider.py
python tests/test_model_profile.py
python tests/test_merged_plugin.py
python tests/test_vision_image.py
python tests/test_vision_lane.py
python tests/test_vision_tools.py
python tests/test_image_tools.py
```
