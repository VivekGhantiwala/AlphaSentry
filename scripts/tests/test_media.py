from __future__ import annotations

import binascii
import hashlib
import importlib
import json
import shutil
import struct
import zlib
from pathlib import Path

import pytest
from PIL import Image, ImageDraw


def test_demo_media_meets_public_asset_contract() -> None:
    media = importlib.import_module("scripts.verify_media")
    root = Path(__file__).resolve().parents[2]

    result = media.verify_assets(root / "docs" / "assets" / "demo")

    assert result["screenshot_count"] == 4
    assert result["all_demo_labels_visible"] is True
    assert result["social_preview"]["width"] == 1280
    assert result["social_preview"]["height"] == 640
    assert result["social_preview"]["bytes_under_1mb"] is True
    assert 15 <= result["gif"]["duration_seconds"] <= 20
    assert result["gif"]["bytes_under_3mb"] is True
    assert result["embedded_metadata_clean"] is True


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", binascii.crc32(kind + payload) & 0xFFFFFFFF)
    )


def test_rejects_truncated_and_metadata_bearing_pngs(tmp_path: Path) -> None:
    media = importlib.import_module("scripts.verify_media")
    truncated = tmp_path / "truncated.png"
    truncated.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    with pytest.raises(ValueError):
        media._validate_png(truncated)

    embedded = tmp_path / "embedded.png"
    raw = b"\x00\x00\x00\x00"
    embedded.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + _chunk(b"tEXt", b"Author\x00Private Name")
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )
    with pytest.raises(ValueError, match="chunk"):
        media._validate_png(embedded)


def test_rejects_gif_timing_without_an_image_frame(tmp_path: Path) -> None:
    media = importlib.import_module("scripts.verify_media")
    path = tmp_path / "no-frame.gif"
    path.write_bytes(
        b"GIF89a"
        + struct.pack("<HHBBB", 1, 1, 0, 0, 0)
        + b"\x21\xf9\x04\x00"
        + struct.pack("<H", 1800)
        + b"\x00\x00\x3b"
    )

    with pytest.raises(ValueError, match="frame"):
        media._gif_info(path)


def test_rejects_false_loaded_state_and_painted_out_label(tmp_path: Path) -> None:
    media = importlib.import_module("scripts.verify_media")
    root = Path(__file__).resolve().parents[2]
    source = root / "docs" / "assets" / "demo"
    copied = tmp_path / "demo"
    shutil.copytree(source, copied)
    manifest_path = copied / "capture-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    signal = next(entry for entry in manifest["screenshots"] if entry["file"] == "signal-room.png")
    signal["loaded_state"] = {"bar_count": "0 bars"}
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="loaded state"):
        media.verify_assets(copied)

    signal["loaded_state"] = {"bar_count": "180 bars", "chart_visible": True}
    box = signal["label_box"]
    image_path = copied / signal["file"]
    with Image.open(image_path) as image:
        painted = image.convert("RGB")
    ImageDraw.Draw(painted).rectangle(
        (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"]),
        fill=(0, 0, 0),
    )
    painted.save(image_path)
    signal["sha256"] = hashlib.sha256(image_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="label proof"):
        media.verify_assets(copied)
