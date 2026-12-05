import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "edge"))

from edge_worker.__main__ import LatestFrameBuffer, Mode  # noqa: E402


def read_manifest(path: Path | None = None) -> list[dict[str, str]]:
    manifest = path or ROOT / "data/bankvision/sources.csv"
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if len(rows) != 30:
        raise ValueError("manifest must contain exactly 30 supplied candidate URLs")
    return rows


def test_modes_and_latest_frame_buffer():
    assert {mode.value for mode in Mode} == {"IMAGE_REPLAY", "VIDEO_REPLAY", "LIVE_CAMERA"}
    buffer = LatestFrameBuffer()
    buffer.put("old")
    buffer.put("new")
    assert buffer.get() == "new"


def test_manifest_keeps_30_candidates_rights_pending():
    candidates = read_manifest()
    assert len(candidates) == 30
    assert [row["image_id"] for row in candidates] == [f"{n:02}" for n in range(1, 31)]
    assert all(row["reuse_status"].startswith("pending") for row in candidates)


def test_nonempty_manifest_requires_exactly_30(tmp_path):
    manifest = tmp_path / "sources.csv"
    with manifest.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["image_id", "direct_image_url", "license",
                                                  "attribution", "reuse_status"])
        writer.writeheader()
        writer.writerow({"image_id": "01", "direct_image_url": "https://example.invalid",
                         "license": "unknown", "attribution": "unknown",
                         "reuse_status": "pending_rights"})
    with pytest.raises(ValueError, match="exactly 30"):
        read_manifest(manifest)
