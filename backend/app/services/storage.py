"""File storage: local disk by default, S3-compatible when configured.

Uploads are validated by content sniffing and re-encoded, never trusted by filename.
Production must not rely on an ephemeral container filesystem - set TERP_STORAGE_BACKEND=s3
(or mount a persistent disk), documented in docs/DEPLOYMENT.md.
"""
from __future__ import annotations

import hashlib
import io
import logging
import uuid
from pathlib import Path

from app.config import get_settings

log = logging.getLogger(__name__)
ALLOWED_MIME = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_DIMENSION = 2000


class UploadError(ValueError):
    pass


def validate_and_store(data: bytes, *, prefix: str = "reports", max_bytes: int | None = None) -> dict:
    settings = get_settings()
    limit = (max_bytes or settings.max_upload_mb * 1024 * 1024)
    if len(data) == 0:
        raise UploadError("empty file")
    if len(data) > limit:
        raise UploadError(f"file exceeds the {limit/1024/1024:.0f} MB limit")

    try:
        from PIL import Image
    except ImportError as exc:  # pragma: no cover
        raise UploadError("image processing unavailable") from exc

    try:
        probe = Image.open(io.BytesIO(data))
        probe.verify()                       # detects truncated/corrupt files
        img = Image.open(io.BytesIO(data))
    except Exception as exc:
        raise UploadError("file is not a readable image") from exc

    if img.format and f"image/{img.format.lower()}" not in ALLOWED_MIME:
        raise UploadError(f"unsupported image format: {img.format}")
    width, height = img.size
    if width < 64 or height < 64:
        raise UploadError("image too small (minimum 64x64)")
    if width * height > 40_000_000:
        raise UploadError("image dimensions too large")

    # Re-encode: strips EXIF (including GPS that the user did not intend to share) and
    # any embedded payloads from the original file.
    img = img.convert("RGB")
    if max(width, height) > MAX_DIMENSION:
        ratio = MAX_DIMENSION / max(width, height)
        img = img.resize((int(width * ratio), int(height * ratio)))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85, optimize=True)
    payload = buf.getvalue()

    digest = hashlib.sha256(payload).hexdigest()
    name = f"{prefix}/{uuid.uuid4().hex}{ALLOWED_MIME['image/jpeg']}"

    if settings.storage_backend == "s3":  # pragma: no cover - requires boto3 + credentials
        import boto3

        s3 = boto3.client("s3", endpoint_url=settings.s3_endpoint)
        s3.put_object(Bucket=settings.s3_bucket, Key=name, Body=payload, ContentType="image/jpeg")
        uri = f"s3://{settings.s3_bucket}/{name}"
    else:
        root = Path(settings.storage_dir)
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(payload)
        uri = f"local://{name}"

    return {
        "uri": uri, "checksum": digest, "bytes": len(payload),
        "width": img.size[0], "height": img.size[1],
        "exif_stripped": True,
    }


def read_stored(uri: str) -> bytes | None:
    settings = get_settings()
    if uri.startswith("local://"):
        p = Path(settings.storage_dir) / uri[len("local://"):]
        return p.read_bytes() if p.exists() else None
    return None
