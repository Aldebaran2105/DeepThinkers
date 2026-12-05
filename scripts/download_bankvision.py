"""Opt-in, rights-gated downloader for the BankVision manifest."""

from __future__ import annotations

import argparse
import csv
import hashlib
import time
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MAX_BYTES = 15 * 1024 * 1024
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}
TIMEOUT_SECONDS = 12
RETRIES = 3
ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "api-MVP/data/bankvision/sources.csv"


def read_manifest(path: Path = MANIFEST) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        candidates = list(csv.DictReader(file))
    if len(candidates) != 30:
        raise ValueError("manifest must contain exactly 30 supplied candidates")
    return candidates


def fetch(url: str) -> tuple[bytes, str]:
    for attempt in range(RETRIES):
        try:
            request = Request(url, headers={"User-Agent": "BankVisionResearch/1.0"})
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                mime = response.headers.get_content_type().lower()
                if mime not in ALLOWED_MIME:
                    raise ValueError(f"unsupported MIME type: {mime}")
                data = response.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise ValueError("response exceeds size limit")
                return data, mime
        except HTTPError as exc:
            if exc.code == 403 or exc.code in (401, 402):
                raise PermissionError(f"HTTP {exc.code}; access denied, not bypassing") from exc
            if exc.code not in (408, 429, 500, 502, 503, 504) or attempt + 1 == RETRIES:
                raise
        except (URLError, TimeoutError):
            if attempt + 1 == RETRIES:
                raise
        time.sleep(0.5 * (2**attempt))
    raise RuntimeError("unreachable")


def verify_image(data: bytes) -> tuple[int, int]:
    from PIL import Image

    from io import BytesIO

    with Image.open(BytesIO(data)) as image:
        image.verify()
        return image.size


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-authorized-download", action="store_true")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--output", type=Path, default=ROOT / "api-MVP/data/bankvision/raw")
    args = parser.parse_args()
    if not args.allow_authorized_download:
        parser.error("downloads require --allow-authorized-download")
    candidates = read_manifest(args.manifest)
    if len(candidates) != 30:
        parser.error("manifest lacks the exact 30 user-supplied candidate URLs; nothing downloaded")
    authorized = [item for item in candidates
                  if item.get("reuse_status", "").startswith("authorized:")
                  and item.get("license", "unknown") not in {"", "unknown"}
                  and item.get("attribution", "").strip()]
    if not authorized:
        parser.error("no candidate has documented reuse authorization")
    args.output.mkdir(parents=True, exist_ok=True)
    seen_sha: set[str] = set()
    seen_phash: set[str] = set()
    try:
        import imagehash
        from PIL import Image
        from io import BytesIO
    except ImportError as exc:
        parser.error(f"install pinned downloader dependencies first: {exc}")
    for item in authorized:
        url = item["direct_image_url"]
        try:
            data, _mime = fetch(url)
            dimensions = verify_image(data)
            digest = hashlib.sha256(data).hexdigest()
            with Image.open(BytesIO(data)) as image:
                perceptual = str(imagehash.phash(image.convert("RGB")))
                normalized = image.convert("RGB")
            if digest in seen_sha or perceptual in seen_phash:
                print(json.dumps({"image_id": item["image_id"], "status": "duplicate", "sha256": digest}))
                continue
            seen_sha.add(digest)
            seen_phash.add(perceptual)
            normalized.save(args.output / f"{item['image_id']}.jpg", format="JPEG", quality=95)
            # Do not log URLs, source rows, faces, or image content.
            print(json.dumps({"image_id": item["image_id"], "sha256": digest,
                              "dimensions": dimensions, "status": "saved"}))
        except Exception as exc:
            print(json.dumps({"status": "skipped", "error": type(exc).__name__}))


if __name__ == "__main__":
    main()
