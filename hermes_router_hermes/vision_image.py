"""Resolve an image reference into the ``image_url`` content part the router reads.

Accepts an http(s) URL, a ``data:image/`` URL, a ``file://`` URI or a local path.
Local files are identified by their magic bytes (never the extension) and size
checked BEFORE they are base64-encoded, so a wrong or oversized file is refused
here without a network call.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Dict, Optional
from urllib.parse import urlparse
from urllib.request import url2pathname

DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024

_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"BM", "image/bmp"),
)


class ImageError(ValueError):
    """The image reference cannot be sent. ``code``: empty | unreadable | not_image | too_large."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _sniff_mime(head: bytes) -> Optional[str]:
    for magic, mime in _MAGIC:
        if head.startswith(magic):
            return mime
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def _part(url: str) -> Dict[str, object]:
    return {"type": "image_url", "image_url": {"url": url}}


def _local_path(source: str) -> Path:
    if source.lower().startswith("file:"):
        return Path(url2pathname(urlparse(source).path))
    return Path(source)


def build_image_part(source: str, max_bytes: int = DEFAULT_MAX_IMAGE_BYTES) -> Dict[str, object]:
    ref = (source or "").strip().strip("\"'").strip() if isinstance(source, str) else ""
    if not ref:
        raise ImageError("empty", "no image was provided")
    lowered = ref.lower()
    if lowered.startswith(("http://", "https://", "data:image/")):
        return _part(ref)

    path = _local_path(ref)
    try:
        size = path.stat().st_size
        if size > max_bytes:
            raise ImageError("too_large", f"image is {size} bytes; the limit is {max_bytes}")
        data = path.read_bytes()
    except ImageError:
        raise
    except OSError as exc:
        raise ImageError("unreadable", f"cannot read the image file: {exc.strerror or exc}") from exc

    mime = _sniff_mime(data[:16])
    if mime is None:
        raise ImageError("not_image", "the file is not a supported image (png, jpeg, gif, webp, bmp)")
    return _part(f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}")
