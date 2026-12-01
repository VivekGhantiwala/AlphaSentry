"""Sanitize and verify AlphaSentry's public demo media assets."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import struct
import subprocess
import zlib
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageStat

LABEL = "DEMO DATA · SYNTHETIC"
SCREENSHOTS = {
    "signal-room.png",
    "prediction.png",
    "options-lab.png",
    "mobile-signal-room.png",
}
SOCIAL = "social-preview.png"
GIF = "demo-walkthrough.gif"
_PNG_CORE_CHUNKS = {b"IHDR", b"IDAT", b"IEND"}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _validate_png(path: Path) -> Image.Image:
    payload = path.read_bytes()
    if payload[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a valid PNG: {path}")
    position = 8
    chunks: list[tuple[bytes, bytes]] = []
    while position < len(payload):
        if position + 12 > len(payload):
            raise ValueError(f"Truncated PNG chunk: {path}")
        length = struct.unpack(">I", payload[position : position + 4])[0]
        end = position + 12 + length
        if end > len(payload):
            raise ValueError(f"Truncated PNG chunk: {path}")
        kind = payload[position + 4 : position + 8]
        data = payload[position + 8 : position + 8 + length]
        expected_crc = struct.unpack(">I", payload[position + 8 + length : end])[0]
        if zlib.crc32(kind + data) & 0xFFFFFFFF != expected_crc:
            raise ValueError(f"Invalid PNG chunk CRC: {path}")
        if kind not in _PNG_CORE_CHUNKS:
            raise ValueError(f"Unchecked ancillary PNG chunk {kind!r}: {path}")
        chunks.append((kind, data))
        position = end
        if kind == b"IEND":
            break
    kinds = [kind for kind, _ in chunks]
    if not kinds or kinds[0] != b"IHDR" or kinds[-1] != b"IEND" or b"IDAT" not in kinds:
        raise ValueError(f"Incomplete PNG structure: {path}")
    if position != len(payload) or kinds.count(b"IHDR") != 1 or kinds.count(b"IEND") != 1:
        raise ValueError(f"Unexpected PNG data: {path}")
    try:
        with Image.open(path) as opened:
            if opened.format != "PNG":
                raise ValueError(f"Not a PNG image: {path}")
            opened.load()
            return opened.convert("RGB").copy()
    except OSError as error:
        raise ValueError(f"Invalid PNG image data: {path}") from error


def _read_subblocks(payload: bytes, position: int) -> tuple[list[bytes], int]:
    blocks = []
    while True:
        if position >= len(payload):
            raise ValueError("Truncated GIF sub-blocks.")
        size = payload[position]
        position += 1
        if size == 0:
            return blocks, position
        if position + size > len(payload):
            raise ValueError("Truncated GIF sub-block.")
        blocks.append(payload[position : position + size])
        position += size


def _gif_structure(payload: bytes) -> tuple[int, list[str]]:
    if len(payload) < 14 or payload[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError("Not a valid GIF.")
    packed = payload[10]
    position = 13 + (3 * 2 ** ((packed & 7) + 1) if packed & 0x80 else 0)
    frame_count = 0
    findings: list[str] = []
    trailer_seen = False
    while position < len(payload):
        marker = payload[position]
        position += 1
        if marker == 0x3B:
            trailer_seen = True
            break
        if marker == 0x21:
            if position >= len(payload):
                raise ValueError("Truncated GIF extension.")
            label = payload[position]
            position += 1
            if label == 0xF9:
                if (
                    position + 6 > len(payload)
                    or payload[position] != 4
                    or payload[position + 5] != 0
                ):
                    raise ValueError("Invalid GIF graphic-control extension.")
                position += 6
            elif label == 0xFF:
                if position >= len(payload):
                    raise ValueError("Truncated GIF application extension.")
                size = payload[position]
                position += 1
                if position + size > len(payload):
                    raise ValueError("Truncated GIF application identifier.")
                application = payload[position : position + size]
                position += size
                blocks, position = _read_subblocks(payload, position)
                valid_loop = (
                    application in (b"NETSCAPE2.0", b"ANIMEXTS1.0")
                    and len(blocks) == 1
                    and len(blocks[0]) == 3
                    and blocks[0][0] == 1
                )
                if not valid_loop:
                    findings.append(f"Unchecked GIF application payload: {application!r}")
            else:
                _, position = _read_subblocks(payload, position)
                findings.append(f"Unchecked GIF metadata extension: 0x{label:02x}")
        elif marker == 0x2C:
            if position + 9 > len(payload):
                raise ValueError("Truncated GIF image descriptor.")
            image_packed = payload[position + 8]
            position += 9
            if image_packed & 0x80:
                position += 3 * 2 ** ((image_packed & 7) + 1)
            if position >= len(payload):
                raise ValueError("Missing GIF image data.")
            position += 1
            blocks, position = _read_subblocks(payload, position)
            if not blocks:
                raise ValueError("Missing GIF image frame data.")
            frame_count += 1
        else:
            raise ValueError(f"Unexpected GIF block 0x{marker:02x}.")
    if not trailer_seen or position != len(payload):
        raise ValueError("Incomplete or trailing GIF data.")
    if frame_count == 0:
        raise ValueError("GIF must contain at least one image frame.")
    return frame_count, findings


def _gif_info(path: Path) -> tuple[int, int, float, list[str], list[Image.Image]]:
    payload = path.read_bytes()
    raw_frame_count, findings = _gif_structure(payload)
    frames = []
    duration = 0.0
    try:
        with Image.open(path) as opened:
            if opened.format != "GIF" or opened.n_frames < 1:
                raise ValueError(f"Not a valid animated GIF: {path}")
            width, height = opened.size
            for index in range(opened.n_frames):
                opened.seek(index)
                opened.load()
                duration += float(opened.info.get("duration", 0)) / 1000
                if index in {0, opened.n_frames // 2, opened.n_frames - 1}:
                    frames.append(opened.convert("RGB").copy())
            if opened.n_frames != raw_frame_count:
                raise ValueError("GIF frame structure disagrees with decoder.")
            info = opened.info
            if info.get("comment") or info.get("xmp"):
                findings.append("GIF decoder exposed comment/XMP metadata.")
    except OSError as error:
        raise ValueError(f"Invalid GIF image data: {path}") from error
    return width, height, duration, findings, frames


def _run_exiftool(arguments: list[str], paths: list[Path]) -> str:
    payload = "".join(f"{path}\n" for path in paths).encode("utf-8")
    result = subprocess.run(
        [
            "exiftool",
            "-charset",
            "filename=UTF8",
            "-charset",
            "exiftool=UTF8",
            *arguments,
            "-@",
            "-",
        ],
        input=payload,
        capture_output=True,
    )
    stdout = result.stdout.decode("utf-8")
    stderr = result.stderr.decode("utf-8")
    if result.returncode:
        raise RuntimeError(f"ExifTool failed ({result.returncode}): {stderr.strip()}")
    return stdout


def _metadata(paths: list[Path]) -> list[dict[str, Any]]:
    return json.loads(_run_exiftool(["-json", "-G1", "-a", "-s"], paths))


def _embedded_findings(records: list[dict[str, Any]]) -> list[str]:
    findings = []
    forbidden_groups = ("EXIF:", "XMP:", "IPTC:")
    forbidden_names = {
        "artist",
        "author",
        "comment",
        "creator",
        "description",
        "gpslatitude",
        "gpslongitude",
        "software",
        "usercomment",
    }
    for record in records:
        source = Path(str(record.get("SourceFile", "unknown"))).name
        for key in record:
            if key.startswith(forbidden_groups):
                findings.append(f"{source}: {key}")
                continue
            group, _, name = key.partition(":")
            if group != "System" and name.lower() in forbidden_names:
                findings.append(f"{source}: {key}")
    return findings


def _label_matches(
    image: Image.Image,
    encoded_proof: str,
    box: dict[str, Any],
    *,
    max_mean_difference: float = 1.0,
) -> bool:
    try:
        with Image.open(io.BytesIO(base64.b64decode(encoded_proof, validate=True))) as opened:
            proof = opened.convert("RGB").copy()
    except (OSError, ValueError) as error:
        raise ValueError("Invalid label proof PNG.") from error
    x = int(box["x"])
    y = int(box["y"])
    for offset_y in range(-2, 3):
        for offset_x in range(-2, 3):
            crop = image.crop(
                (
                    x + offset_x,
                    y + offset_y,
                    x + offset_x + proof.width,
                    y + offset_y + proof.height,
                )
            )
            if crop.size != proof.size:
                continue
            difference = ImageChops.difference(crop, proof)
            if sum(ImageStat.Stat(difference).mean) / 3 < max_mean_difference:
                return True
    return False


def _loaded_state_valid(entry: dict[str, Any]) -> bool:
    state = entry.get("loaded_state", {})
    if entry["file"] == "prediction.png":
        return state.get("forecast_count") == 3 and state.get("forecast_visible") is True
    if entry["file"] == "options-lab.png":
        return state.get("option_table_visible") is True
    return state.get("bar_count") == "180 bars" and state.get("chart_visible") is True


def sanitize_assets(directory: Path) -> dict[str, Any]:
    """Remove embedded metadata and refresh public hashes."""
    manifest_path = directory / "capture-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    paths = [*sorted(directory.glob("*.png")), directory / GIF]
    command_output = _run_exiftool(["-overwrite_original", "-all="], paths).strip()
    for entry in manifest["screenshots"]:
        entry["sha256"] = _sha256(directory / entry["file"])
    capture = manifest.pop("animation_capture", manifest.get("animation", {}))
    manifest["animation"] = {
        **capture,
        "file": GIF,
        "kind": "gif",
        "label": LABEL,
        "sha256": _sha256(directory / GIF),
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    metadata = _metadata(paths)
    findings = _embedded_findings(metadata)
    if findings:
        raise ValueError(f"Embedded metadata remains after sanitation: {findings}")
    return {
        "command_output": command_output,
        "files": [path.name for path in paths],
        "exiftool": metadata,
    }


def verify_assets(directory: Path) -> dict[str, Any]:
    """Return measured media evidence or reject an incomplete/unsafe asset set."""
    manifest = json.loads((directory / "capture-manifest.json").read_text(encoding="utf-8"))
    if manifest.get("data_mode") != "synthetic" or manifest.get("label") != LABEL:
        raise ValueError("Capture manifest must identify synthetic demo data.")
    screenshots = manifest.get("screenshots", [])
    regular = {entry["file"] for entry in screenshots if entry.get("kind") == "screenshot"}
    if regular != SCREENSHOTS:
        raise ValueError(f"Expected screenshots {sorted(SCREENSHOTS)}, received {sorted(regular)}")
    if {entry["file"] for entry in screenshots if entry.get("kind") == "social-preview"} != {
        SOCIAL
    }:
        raise ValueError("Exactly one social preview is required.")

    pngs: dict[str, Image.Image] = {}
    for entry in screenshots:
        path = directory / entry["file"]
        if _sha256(path) != entry.get("sha256"):
            raise ValueError(f"Hash mismatch: {entry['file']}")
        pngs[entry["file"]] = _validate_png(path)
        if not _loaded_state_valid(entry):
            raise ValueError(f"Invalid loaded state evidence: {entry['file']}")
        if entry.get("label") != LABEL or not _label_matches(
            pngs[entry["file"]], entry.get("label_proof_png", ""), entry.get("label_box", {})
        ):
            raise ValueError(f"Visible label proof failed: {entry['file']}")

    animation = manifest.get("animation", {})
    gif = directory / GIF
    if animation.get("file") != GIF or animation.get("sha256") != _sha256(gif):
        raise ValueError("GIF manifest entry is missing or stale.")
    loaded_states = animation.get("loaded_states", {})
    if not (
        loaded_states.get("chart", {}).get("bar_count") == "180 bars"
        and loaded_states.get("prediction", {}).get("forecast_count") == 3
        and loaded_states.get("options", {}).get("option_table_visible") is True
    ):
        raise ValueError("Invalid GIF loaded state evidence.")
    gif_width, gif_height, duration, findings, gif_frames = _gif_info(gif)
    if animation.get("label") != LABEL or not all(
        _label_matches(
            frame,
            animation.get("label_proof_png", ""),
            animation.get("label_box", {}),
            max_mean_difference=5.0,
        )
        for frame in gif_frames
    ):
        raise ValueError("Visible GIF label proof failed.")

    social = directory / SOCIAL
    social_width, social_height = pngs[SOCIAL].size
    result = {
        "screenshot_count": len(regular),
        "all_demo_labels_visible": True,
        "social_preview": {
            "width": social_width,
            "height": social_height,
            "bytes": social.stat().st_size,
            "bytes_under_1mb": social.stat().st_size < 1_000_000,
        },
        "gif": {
            "width": gif_width,
            "height": gif_height,
            "duration_seconds": round(duration, 3),
            "bytes": gif.stat().st_size,
            "bytes_under_3mb": gif.stat().st_size < 3_000_000,
        },
        "embedded_metadata_clean": not findings,
        "embedded_metadata_findings": findings,
    }
    if (social_width, social_height) != (1280, 640):
        raise ValueError("Social preview must be exactly 1280x640.")
    if not (15 <= duration <= 20):
        raise ValueError("GIF duration must be between 15 and 20 seconds.")
    if not result["social_preview"]["bytes_under_1mb"]:
        raise ValueError("Social preview exceeds 1 MB.")
    if not result["gif"]["bytes_under_3mb"]:
        raise ValueError("GIF exceeds 3 MB.")
    if findings:
        raise ValueError(f"Embedded metadata remains: {findings}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Sanitize and verify demo media.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--log", type=Path)
    arguments = parser.parse_args()
    sanitation = sanitize_assets(arguments.directory) if arguments.sanitize else None
    result = verify_assets(arguments.directory)
    payload = {"sanitation": sanitation, "verification": result}
    if arguments.log:
        arguments.log.parent.mkdir(parents=True, exist_ok=True)
        arguments.log.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
