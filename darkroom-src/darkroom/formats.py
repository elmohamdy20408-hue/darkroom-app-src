"""Supported photo formats: one list for the Open dialog, drag-drop, folder import and the in-app formats list.

Decoding order: RAW extensions go to rawpy (falling back to Pillow); everything else goes to Pillow, which sniffs the
file header, so a wrong or missing extension still opens; if Pillow cannot read it, rawpy is tried as a last resort."""
from __future__ import annotations

import os

import numpy as np
from PIL import Image, ImageFile

from . import rawio

ImageFile.LOAD_TRUNCATED_IMAGES = True   # a photo cut off at the end still opens (the missing part is grey)

HEIF_OK = False
try:  # optional: HEIC / HEIF (iPhone). Present in the Windows build, may be missing elsewhere.
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIF_OK = True
except Exception:  # pragma: no cover
    HEIF_OK = False

GROUPS = [
    ("JPEG", [".jpg", ".jpeg", ".jpe", ".jif", ".jfif", ".jfi"]),
    ("PNG / APNG", [".png", ".apng"]),
    ("WebP", [".webp"]),
    ("HEIC / HEIF", [".heic", ".heif", ".hif"]),
    ("AVIF", [".avif", ".avifs"]),
    ("TIFF", [".tif", ".tiff"]),
    ("BMP", [".bmp", ".dib"]),
    ("GIF (first frame)", [".gif"]),
    ("ICO / CUR / ICNS", [".ico", ".cur", ".icns"]),
    ("PSD (flattened)", [".psd"]),
    ("JPEG 2000", [".jp2", ".j2k", ".jpf", ".jpx", ".j2c"]),
    ("Other", [".tga", ".dds", ".ppm", ".pgm", ".pbm", ".pnm", ".pcx", ".sgi", ".ras", ".qoi", ".mpo", ".pfm", ".xbm", ".xpm"]),
]
RAW_EXTRA = {".iiq", ".dcr", ".k25", ".cap", ".fff", ".rwz", ".gpr", ".bay", ".mdc", ".dc2", ".cr3"}
rawio.RAW_EXTENSIONS = frozenset(set(rawio.RAW_EXTENSIONS) | RAW_EXTRA)

PIL_EXTS = frozenset(e for _n, es in GROUPS for e in es)
RAW_EXTS = rawio.RAW_EXTENSIONS
ALL_EXTS = frozenset(PIL_EXTS | RAW_EXTS)


def ext_of(path) -> str:
    return os.path.splitext(str(path))[1].lower()


def is_supported_name(path) -> bool:
    """By extension, case-insensitive. (Files with no or a wrong extension are still tried when opened directly.)"""
    return ext_of(path) in ALL_EXTS


def dialog_filter() -> str:
    allx = " ".join("*" + e for e in sorted(ALL_EXTS))
    pil = " ".join("*" + e for e in sorted(PIL_EXTS))
    raw = " ".join("*" + e for e in sorted(RAW_EXTS))
    jpeg = " ".join("*" + e for e in GROUPS[0][1])
    return ";;".join([f"All photos ({allx})", f"JPEG ({jpeg})", f"Pictures ({pil})", f"RAW ({raw})", "All files (*)"])


def formats_text() -> str:
    lines = []
    for name, es in GROUPS:
        if name.startswith("HEIC") and not HEIF_OK:
            continue
        lines.append(f"{name}: " + " ".join(es))
    lines.append("RAW (Canon, Nikon, Sony, Fuji, Olympus, Panasonic, Pentax, Adobe DNG, Leica, Hasselblad, Phase One...): " + " ".join(sorted(RAW_EXTS)))
    lines.append("Upper or lower case both work. A file with a wrong or missing extension is opened by its header.")
    return "\n".join(lines)


def _to_8bit_rgb(img: Image.Image) -> Image.Image:
    if img.mode in ("I;16", "I;16L", "I;16B", "I;16N", "I", "F"):
        a = np.asarray(img, dtype=np.float64)
        hi = 65535.0 if img.mode.startswith("I;16") else max(float(a.max()), 1.0)
        a = np.clip(a / hi * 255.0, 0, 255).astype(np.uint8)
        return Image.fromarray(a, "L").convert("RGB")
    return img


def load_any(path: str) -> Image.Image:
    """Open one photo. Raises ValueError with a readable reason when nothing can decode it."""
    path = str(path)
    if not os.path.isfile(path):
        raise ValueError("file not found")
    errors = []
    if rawio.is_raw_path(path):
        try:
            return rawio.decode_raw_image(path)
        except (rawio.RawDecodeError, rawio.RawUnavailableError) as e:
            errors.append(f"RAW: {e}")
    try:
        img = Image.open(path)
        img.load()
        return _to_8bit_rgb(img)
    except Exception as e:
        errors.append(f"image: {type(e).__name__}: {e}")
    if not rawio.is_raw_path(path):
        try:  # wrong or missing extension on a RAW file
            return _raw_forced(path)
        except Exception as e:
            errors.append(f"RAW sniff: {type(e).__name__}")
    raise ValueError("cannot read this file as a photo (" + "; ".join(errors)[:200] + ")")


def _raw_forced(path):
    import rawpy
    with rawpy.imread(path) as r:
        rgb = r.postprocess(use_camera_wb=True, no_auto_bright=False, output_bps=8)
    return Image.fromarray(rgb)


def load_thumb(path: str, size=(400, 268)) -> Image.Image:
    """Small RGB picture for a tile. JPEGs decode at reduced size (draft mode), so a folder of 100+ photos stays quick."""
    path = str(path)
    if not rawio.is_raw_path(path):
        try:
            im = Image.open(path)
            if im.format == "JPEG":
                im.draft("RGB", (size[0] * 2, size[1] * 2))
            im.load()
            im = _to_8bit_rgb(im)
            if im.mode != "RGB":
                im = im.convert("RGB")
            im.thumbnail(size, Image.BILINEAR)
            return im
        except Exception:
            pass
    im = load_any(path).convert("RGB")
    im.thumbnail(size, Image.BILINEAR)
    return im


def collect_photos(paths, limit: int = 5000) -> list[str]:
    """Files and folders (one level plus sub-folders) -> supported photo paths, sorted, no duplicates."""
    out, seen = [], set()
    for p in paths:
        p = str(p)
        if os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for f in sorted(files):
                    fp = os.path.join(root, f)
                    if not f.startswith(".") and is_supported_name(fp) and fp not in seen:
                        seen.add(fp); out.append(fp)
                if len(out) >= limit:
                    break
        elif os.path.isfile(p) and p not in seen:
            seen.add(p); out.append(p)
    return out
