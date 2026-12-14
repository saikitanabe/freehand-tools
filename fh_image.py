"""fh-image: attach a local image to the Freehand transcript as input_image."""
from __future__ import annotations

import argparse
import base64
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import fh_common as C


def detect_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"GIF8"):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def image_dims(data: bytes, mime: str):
    try:
        if mime == "image/png" and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)
        if mime == "image/gif" and len(data) >= 10:
            w, h = struct.unpack("<HH", data[6:10])
            return int(w), int(h)
        if mime == "image/jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seglen = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return int(w), int(h)
                i += 2 + seglen
    except Exception:
        pass
    return None


def maybe_resize(data: bytes, mime: str, max_dim: int, no_resize: bool):
    dims = image_dims(data, mime)
    if dims is None or max(dims) <= max_dim:
        return data, mime, dims
    if no_resize:
        return data, mime, dims
    sips = shutil.which("sips")
    if not sips:
        raise SystemExit(f"fh-image: image is {dims[0]}x{dims[1]} (> {max_dim}) and 'sips' is not available; "
                         "pass --no-resize to embed it anyway")
    with tempfile.TemporaryDirectory(prefix="fh-image-") as td:
        src = Path(td) / "in"
        out = Path(td) / "out.png"
        src.write_bytes(data)
        proc = subprocess.run([sips, "-Z", str(max_dim), "-s", "format", "png", str(src), "--out", str(out)],
                              capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not out.exists():
            raise SystemExit(f"fh-image: sips resize failed: {proc.stderr.strip()[:200]}")
        resized = out.read_bytes()
    return resized, "image/png", image_dims(resized, "image/png")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="fh-image",
        description="Attach a local image to the current Freehand transcript (visible next call).",
    )
    parser.add_argument("image", help="path to a png/jpeg/gif/webp file")
    parser.add_argument("--text", default=None, help="text accompanying the image")
    parser.add_argument("--max-dim", type=int, default=1024, help="downscale if larger than this (default 1024)")
    parser.add_argument("--no-resize", action="store_true")
    parser.add_argument("--detail", default="auto", choices=["auto", "low", "high"])
    parser.add_argument("--session", help="session id or directory")
    parser.add_argument("--transcript", help="path to transcript.json")
    args = parser.parse_args(argv)

    src = Path(args.image).expanduser()
    if not src.is_file():
        raise SystemExit(f"fh-image: file not found: {src}")
    data = src.read_bytes()
    mime = detect_mime(data)
    if mime is None:
        raise SystemExit(f"fh-image: not a png/jpeg/gif/webp image: {src}")
    orig_dims = image_dims(data, mime)
    data, mime, dims = maybe_resize(data, mime, args.max_dim, args.no_resize)
    dims_text = f"{dims[0]}x{dims[1]}" if dims else "unknown size"
    note = ""
    if orig_dims and dims and orig_dims != dims:
        note = f" (downscaled from {orig_dims[0]}x{orig_dims[1]})"
    uri = "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")
    text = args.text or f"Image: {src.name} ({dims_text}{note}, {mime})"

    path = C.resolve_transcript(args.transcript or args.session)
    transcript = C.load_transcript(path)
    item = {
        "role": "user",
        "content": [
            {"type": "input_text", "text": text},
            {"type": "input_image", "image_url": uri, "detail": args.detail},
        ],
    }
    transcript["items"].append(item)
    C.save_transcript(path, transcript)
    idx = len(transcript["items"]) - 1
    print(f"appended item {idx}: {text} [{dims_text}{note}, {mime}, {len(data)} bytes] "
          f"(~1500 tokens); backup={C.backup_path(path)}")
    return 0
