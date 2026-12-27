# AgyRoute Plugin cho Hermes Agent — Hướng dẫn cài đặt & gọi từng Combo

> Tài liệu dành cho người vận hành & người dùng cuối. Quy trình tự động cho coding agent nằm ở [`docs/HERMES_AGENT_PLUGIN.md`](docs/HERMES_AGENT_PLUGIN.md).

Một lần cài duy nhất nối **toàn bộ bề mặt** của Hermes Agent về **AgyRoute** (`https://api.agyroute.dev`):
- **Inference** (`--provider agyroute`, alias `hermes-router`) — gọi mọi combo chat/agent/SEO/vision qua 1 gateway có auto-failover.
- **Web** (`web_search` → `POST /v1/search`, `web_extract` → `POST /v1/web/fetch`).
- **3 Media Tools**: `router_ocr` (đọc chữ/PDF nguyên văn), `router_vision` (hiểu & phân tích ảnh), **`router_image` (tạo ảnh qua 3 combo ảnh)**.

Một URL, một API key, một sổ chi phí duy nhất.

---

## 1. Cài đặt & khai báo nhanh

```bash
hermes plugins install quangdigiaz/hermes-router-plugin --enable
```

Hoặc pip:

```bash
pip install "git+https://github.com/quangdigiaz/hermes-router-plugin"
```

### Biến môi trường (1 cặp dùng chung cho mọi surface)

```bash
export AGYROUTE_URL="https://api.agyroute.dev"   # tự động chuẩn hoá thêm /v1
export AGYROUTE_KEY="sk-..."                     # tạo tại https://agyroute.dev (Dashboard → Keys)
```

> **Tương thích ngược**: các biến cũ `HERMES_ROUTER_URL` / `HERMES_ROUTER_KEY` vẫn được đọc làm fallback nếu `AGYROUTE_*` chưa đặt.

| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `AGYROUTE_URL` | `https://api.agyroute.dev` | Base URL của AgyRoute (`…/` hay `…/v1` đều hợp lệ) |
| `AGYROUTE_BASE_URL` | — | Alias override chuẩn Hermes (ưu tiên cao hơn `AGYROUTE_URL`) |
| `AGYROUTE_KEY` | none | Bearer API key dùng chung cho chat, web, OCR, vision, tạo ảnh |
| `AGYROUTE_AUX_MODEL` | unset | Combo phụ giá rẻ cho nén context / tạo tiêu đề (khuyên dùng `agent/aux`) |
| `AGYROUTE_MODELS` | unset | Danh sách combo fallback offline khi không fetch được `/v1/models` |
| `AGYROUTE_SEARCH_MODEL` | `auto` | Combo/model cho `POST /v1/search` |
| `AGYROUTE_FETCH_MODEL` | `auto` | Combo/model cho `POST /v1/web/fetch` |
| `AGYROUTE_OCR_MODEL` | `combo/ocr` | Combo cho tool `router_ocr` (`POST /v1/documents/parse`) |
| `AGYROUTE_OCR_MODE` | `allow` | Quyền OCR: `allow` = được gửi tài liệu tới dịch vụ OCR bên ngoài; `local` = chỉ OCR ngay trên máy chủ gateway |
| `AGYROUTE_VISION_MODEL` | `combo/vision` | Combo cho tool `router_vision` (`POST /v1/chat/completions`) |
| `AGYROUTE_VISION_TIMEOUT_S` | `90` | Timeout của `router_ocr` và `router_vision` (giây) |
| `AGYROUTE_VISION_MAX_BYTES` | `8388608` | Dung lượng ảnh trên máy tối đa cho `router_ocr` / `router_vision` (8 MB) |
| `AGYROUTE_IMAGE_MODEL` | `image/quality` | Combo mặc định cho tool `router_image` (`POST /v1/images/generations`) |
| `AGYROUTE_IMAGE_TIMEOUT_S` | `120` | Timeout tạo ảnh (giây) |
| `AGYROUTE_IMAGE_DIR` | temp dir | Thư mục mặc định để lưu file PNG khi gateway trả `b64_json` |

### Nâng cấp từ bản 0.2.x

Plugin đổi tên từ `hermes-router` sang `agyroute`:

- `HERMES_ROUTER_URL` / `HERMES_ROUTER_KEY` và `model.provider hermes-router` vẫn dùng được.
- **Backend web không có tên thay thế.** Nếu đã ghim `hermes-router`, hãy chạy `hermes config set web.search_backend agyroute` và `hermes config set web.extract_backend agyroute`.
- Lệnh CLI đổi thành `hermes agyroute ...`, lệnh trong phiên chat đổi thành `/agyroute-status`.
- URL mặc định đổi từ `http://localhost:20128` sang `https://api.agyroute.dev`. **Người tự host phải đặt `AGYROUTE_URL`** (hoặc giữ `HERMES_ROUTER_URL`).
- Gỡ plugin `hermes-router` cũ để hai bản không cùng chạy.

### Ghim mặc định trong Hermes Agent (tùy chọn)

```bash
hermes config set model.provider agyroute
hermes config set web.search_backend agyroute
hermes config set web.extract_backend agyroute
```

### Kiểm tra nhanh & chẩn đoán

```bash
hermes agyroute status           # xem toàn bộ cấu hình (offline)
hermes agyroute doctor           # kiểm tra offline
hermes agyroute doctor --live    # test thật search + fetch + catalog
hermes agyroute model --live     # liệt kê combo/model từ /v1/models
```

Trong phiên chat: `/agyroute-status [live]`.

---

## 2. Hướng dẫn gọi từng Combo trên AgyRoute

> **Base URL**: `https://api.agyroute.dev/v1` · **Header**: `Authorization: Bearer $AGYROUTE_KEY`
>
> **Nguyên tắc vàng**: AgyRoute bán **combo theo tác vụ** (không cần tự đoán tên model của từng nhà cung cấp). Mỗi combo phải gọi **đúng endpoint** theo loại tác vụ dưới đây.

### Bảng tổng hợp nhanh các Combo

| Nhóm | Combo ID | Endpoint | Dùng khi nào |
|---|---|---|---|
| **Agent / Coding** | `agent/workhorse` | `POST /v1/chat/completions` | Tác vụ coding/agent hằng ngày — cân bằng tốc độ, chất lượng & chi phí |
| **Agent / Coding** | `agent/master` | `POST /v1/chat/completions` | Bài toán khó, kiến trúc hệ thống, debug phức tạp (ưu tiên chất lượng cao nhất) |
| **Agent / Coding** | `agent/aux` | `POST /v1/chat/completions` | Việc phụ nhẹ: nén context, đặt tiêu đề, tóm tắt nhanh, phân loại |
| **Agent / Coding** | `agent/cron` | `POST /v1/chat/completions` | Job định kỳ / batch tự động chạy nền, tiết kiệm chi phí |
| **SEO / Viết bài** | `seo/vietnamese` | `POST /v1/chat/completions` | Viết bài SEO, nội dung tiếng Việt tự nhiên (ưu tiên **Gemini → GPT → Claude**, sàn chất lượng `0.72`, chặn model dễ lẫn tiếng Trung) |
| **Đọc ảnh (Hiểu ảnh)** | `vision` *(hoặc `combo/vision`)* | `POST /v1/chat/completions` *(gửi ảnh trong `messages`)* hoặc tool `router_vision` | Phân tích ảnh, biểu đồ, UI, sản phẩm, hỏi đáp về nội dung ảnh (**Gemini → DeepSeek → Qwen → MiMo → GPT**, `minQuality 0.75`, không dùng Claude chậm) |
| **OCR / Đọc PDF** | `ocr` *(hoặc `combo/ocr`)* | `POST /v1/documents/parse` hoặc tool `router_ocr` | Trích xuất chữ **nguyên văn** từ PDF, hóa đơn, CCCD, ảnh scan (không phải `/v1/chat/completions`!) |
| **Tạo ảnh (Flagship)** | **`image/quality`** | **`POST /v1/images/generations`** hoặc tool `router_image` | Tạo ảnh chất lượng cao nhất từ pool flagship (mặc định khuyên dùng) |
| **Tạo ảnh (Nano Banana / Gemini)** | **`image/nanobana`** | **`POST /v1/images/generations`** hoặc tool `router_image` | Chỉ dùng **Nano Banana 2+ & Gemini 3+ Image** — rất mạnh về banner, infographic, ảnh có chữ tiếng Việt |
| **Tạo ảnh (GPT Image)** | **`image/gpt`** | **`POST /v1/images/generations`** hoặc tool `router_image` | Chỉ dùng **GPT Image 2 / 2.5 (Flare, Sunburst)** — rất mạnh về bố cục nhiều chi tiết, bám sát prompt dài |
| **Embedding (Nhỏ/Rẻ)** | `embed/small` | `POST /v1/embeddings` | Vector embedding giá rẻ cho search/RAG thông thường |
| **Embedding (Lớn)** | `embed/large` | `POST /v1/embeddings` | Vector embedding độ chính xác cao |
| **Embedding (Agent RAG)** | `agent/embedding` | `POST /v1/embeddings` | Pool tổng hợp tự động failover cho bộ nhớ RAG của agent |
| **Web Search / Fetch** | `auto` | `POST /v1/search` · `POST /v1/web/fetch` | Tìm kiếm web & trích xuất Markdown sạch tự failover |
| **Âm thanh (TTS)** | `edge-tts/vi-VN-HoaiMyNeural` | `POST /v1/audio/speech` | Chuyển văn bản thành giọng nói tiếng Việt |

> **Lưu ý**: Combo cũ `image/standard` đã ngừng hỗ trợ từ `2026-12-16`. Hãy chuyển sang một trong 3 combo ảnh bên dưới.

---

## 3. Hướng dẫn chi tiết gọi Combo TẠO ẢNH (quan trọng)

### Phân biệt 3 lane ảnh để không gọi nhầm endpoint
1. **TẠO ẢNH MỚI** (`image/quality`, `image/nanobana`, `image/gpt`) → **BẮT BUỘC gọi `POST /v1/images/generations`** (hoặc tool **`router_image`** trong Hermes Agent). *Không gọi `/v1/chat/completions`!*
2. **ĐỌC / PHÂN TÍCH ẢNH** (`vision`) → gọi `POST /v1/chat/completions` với `content` dạng `image_url` (hoặc tool **`router_vision`**).
3. **TRÍCH XUẤT CHỮ / PDF NGUYÊN VĂN** (`ocr`) → gọi `POST /v1/documents/parse` (hoặc tool **`router_ocr`**).

### Chọn đúng 1 trong 3 combo tạo ảnh

- **`image/quality`** *(mặc định)*: Tự chọn model ảnh flagship tốt nhất đang online và tự failover nếu 1 upstream lỗi. Dùng khi chỉ cần **ảnh đẹp nhất, ổn định nhất**.
- **`image/nanobana`**: Khóa chặt vào họ **Nano Banana 2+ & Gemini 3+ Image**. Chọn khi cần **banner quảng cáo, poster, infographic, ảnh có chữ tiếng Việt rõ nét** hoặc tốc độ nhanh.
- **`image/gpt`**: Khóa chặt vào họ **GPT Image 2 / 2.5 (Flare / Sunburst)**. Chọn khi cần **bố cục phức tạp, nhiều nhân vật/vật thể, bám sát prompt chi tiết dài**.

### Cách 1: Gọi trực tiếp qua `curl` (`POST /v1/images/generations`)

```bash
curl -sS https://api.agyroute.dev/v1/images/generations \
  -H "Authorization: Bearer $AGYROUTE_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "image/nanobana",
    "prompt": "Banner quảng cáo cà phê sữa đá Sài Gòn buổi sáng, ánh nắng ấm, chữ tiếng Việt rõ nét: CÀ PHÊ SÁNG",
    "size": "1536x1024",
    "n": 1
  }'
```

**Các tham số chính trong body JSON:**
- `model` *(bắt buộc)*: `"image/quality"`, `"image/nanobana"`, hoặc `"image/gpt"`.
- `prompt` *(bắt buộc)*: Mô tả ảnh cần vẽ (tiếng Việt hoặc tiếng Anh đều được).
- `size` *(tùy chọn)*: `"1024x1024"` (vuông), `"1536x1024"` (ngang 3:2 / banner), `"1024x1536"` (dọc 2:3 / poster, TikTok, Reels).
- `quality` *(tùy chọn)*: `"high"`, `"medium"`, `"standard"`.
- `n` *(tùy chọn)*: Số lượng ảnh (`1`–`4`, mặc định `1`).

**Định dạng response trả về (chuẩn OpenAI Images API):**
```json
{
  "created": 1765980000,
  "model": "image/nanobana",
  "data": [
    {
      "url": "https://...",
      "b64_json": "iVBORw0KGgo...",
      "revised_prompt": "..."
    }
  ]
}
```
*(Tùy upstream thực tế trả về `url` hoặc `b64_json` — code client nên kiểm tra cả hai; tool `router_image` của plugin tự động xử lý cả hai và lưu `b64_json` ra file `.png` giúp bạn.)*

### Cách 2: Gọi bằng OpenAI Python SDK

```python
import base64
from openai import OpenAI

client = OpenAI(
    base_url="https://api.agyroute.dev/v1",
    api_key="sk-...",  # AGYROUTE_KEY
)

resp = client.images.generate(
    model="image/gpt",       # hoặc "image/quality" | "image/nanobana"
    prompt="Studio product photo of a minimalist ceramic mug on oak wood table, soft morning light",
    size="1024x1024",
)

img = resp.data[0]
if img.b64_json:
    with open("output.png", "wb") as f:
        f.write(base64.b64decode(img.b64_json))
else:
    print("Image URL:", img.url)
```

### Cách 3: Gọi ngay trong Hermes Agent bằng tool `router_image`

Sau khi cài plugin và bật toolset `router_image` (và `router_vision` nếu dùng OCR/Vision) trong `hermes tools`:

- Bạn chỉ cần nhắn cho agent:
  - *"Tạo ảnh banner 1536x1024 bằng combo nanobana..."* → Agent gọi `router_image(prompt=..., combo="nanobana", size="1536x1024")`.
  - *"Vẽ ảnh sản phẩm bằng combo gpt và lưu ra `./banner.png`"* → Agent gọi `router_image(prompt=..., combo="gpt", output_path="./banner.png")`.
  - Không nói combo nào → mặc định dùng `image/quality` (hoặc biến `AGYROUTE_IMAGE_MODEL`).

---

## 4. Ví dụ nhanh gọi các combo khác

### Chat / Agent / SEO (`POST /v1/chat/completions`)

```bash
# Viết bài SEO tiếng Việt (Gemini -> GPT -> Claude)
curl -sS https://api.agyroute.dev/v1/chat/completions \
  -H "Authorization: Bearer $AGYROUTE_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "seo/vietnamese",
    "messages": [{"role": "user", "content": "Viết dàn ý bài SEO 1500 từ về máy lọc nước ion kiềm"}],
    "stream": true
  }'

# Trong Hermes CLI:
hermes chat --provider agyroute -m agent/workhorse -q "Refactor hàm parseConfig"
hermes chat --provider agyroute -m seo/vietnamese -q "Viết meta description chuẩn SEO"
```

### Đọc ảnh (`vision` — `POST /v1/chat/completions`)

```bash
curl -sS https://api.agyroute.dev/v1/chat/completions \
  -H "Authorization: Bearer $AGYROUTE_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "vision",
    "messages": [{
      "role": "user",
      "content": [
        {"type": "text", "text": "Mô tả bố cục và màu sắc chính trong ảnh này"},
        {"type": "image_url", "image_url": {"url": "https://example.com/photo.png"}}
      ]
    }]
  }'
```

### OCR / Đọc PDF (`ocr` — `POST /v1/documents/parse`)

**Trong Hermes Agent:** bật toolset **`router_vision`** trong `hermes tools` (toolset này gồm cả `router_ocr` và `router_vision`), khởi động lại Hermes rồi nhắn, ví dụ: *"đọc chữ trong ảnh ./hoa-don.jpg"*.

| Đầu vào của `router_ocr` | Hỗ trợ |
|---|---|
| Ảnh trên máy (PNG, JPEG, GIF, WebP, BMP) | Có, tối đa 8 MB |
| Link `https://` tới ảnh hoặc PDF | Có, gateway tự tải về |
| File PDF trên máy | Không: gọi API bên dưới |

**Gọi API trực tiếp** (body JSON, mặc định tối đa 25 MB). `file` nhận base64 hoặc data URI; nếu là link công khai thì dùng `url` thay cho `file`:

```bash
printf '{"model":"ocr","ocr":"allow","filename":"hoa-don.pdf","file":"%s"}' "$(base64 < hoa-don.pdf | tr -d '\n')" \
  | curl -sS https://api.agyroute.dev/v1/documents/parse \
      -H "Authorization: Bearer $AGYROUTE_KEY" \
      -H "Content-Type: application/json" \
      -d @-
```

Chữ đọc được nằm trong `content.text`. Trường `ocr` quyết định tài liệu được xử lý ở đâu:

| `ocr` | Ý nghĩa |
|---|---|
| `never` (mặc định của API) | Không OCR. Bản scan sẽ báo lỗi `document_needs_ocr` |
| `local` | Chỉ OCR trên máy chủ gateway. Dùng cho CCCD, giấy tờ ngân hàng |
| `allow` (mặc định của plugin) | Được gửi tài liệu tới cả dịch vụ OCR bên ngoài |

Muốn `router_ocr` chỉ dùng `local`, đặt `AGYROUTE_OCR_MODE=local`.

`router_ocr` còn nhận `instructions`, ví dụ "chỉ lấy tổng tiền". Tool đọc nguyên văn trước, rồi dùng `AGYROUTE_AUX_MODEL` (mặc định `agent/aux`) để lọc theo yêu cầu; bước lọc này tính thêm token chat. Kết quả nằm trong `text`, bản nguyên văn nằm trong `full_text`. Nếu `instructions_applied` là `false` thì `text` là bản nguyên văn. Khi đặt `AGYROUTE_OCR_MODE=local`, bước lọc bị bỏ qua để nội dung không tới model bên ngoài.

### Embedding (`POST /v1/embeddings`)

```bash
curl -sS https://api.agyroute.dev/v1/embeddings \
  -H "Authorization: Bearer $AGYROUTE_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "embed/small", "input": "Xin chào AgyRoute"}'
```

---

## 5. Escape hatch & Verify tests

Nếu `--provider agyroute` chưa hiện trong `/model`, copy file self-contained:

```bash
mkdir -p "$HERMES_HOME/plugins/model-providers/agyroute"
cp hermes_router_hermes/model_profile.py \
   "$HERMES_HOME/plugins/model-providers/agyroute/__init__.py"
```

Chạy bộ test đi kèm plugin:

```bash
python tests/test_provider.py
python tests/test_model_profile.py
python tests/test_merged_plugin.py
python tests/test_vision_image.py
python tests/test_vision_lane.py
python tests/test_vision_tools.py
python tests/test_image_tools.py
```
