"""rawio.py - RAW file decode for Darkroom (feature batch R246).

Decodes RAW formats to the app's image convention (uint8 RGB, HxWx3) so a
RAW file enters the same lrrender pipeline as a JPEG/TIFF. Decoding is done
by rawpy, an OPTIONAL dependency: importing this module never fails, and a
clear RawUnavailableError is raised at decode time when rawpy is missing,
so builds without RAW support keep working for JPEG/TIFF/PNG.

Licence note (verified 2026-11-26):
- rawpy is MIT licensed (github.com/letmaik/rawpy LICENSE).
- rawpy's prebuilt wheels bundle LibRaw as a shared library. LibRaw is
  dual-licensed LGPL-2.1 OR CDDL-1.0, recipient's choice
  (libraw.org/about). Using the unmodified shared library via dynamic
  linking is compatible with LGPL-2.1; we modify no LibRaw source.
  Distribution requires shipping notices; see THIRD-PARTY-NOTICES.
"""
from __future__ import annotations

import os

import numpy as np
from PIL import Image

RAW_EXTENSIONS = frozenset({
    ".dng", ".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".sr2",
    ".orf", ".rw2", ".raf", ".pef", ".ptx", ".3fr", ".erf", ".kdc",
    ".mef", ".mos", ".mrw", ".raw", ".rwl", ".srw", ".x3f", ".crw",
})


class RawUnavailableError(RuntimeError):
    """rawpy is not installed in this build/environment."""


class RawDecodeError(RuntimeError):
    """The file could not be decoded as RAW."""


def is_raw_path(path) -> bool:
    return os.path.splitext(str(path))[1].lower() in RAW_EXTENSIONS


def rawpy_available() -> bool:
    try:
        import rawpy  # noqa: F401
        return True
    except ImportError:
        return False


def decode_raw(path, *, half_size: bool = False, use_camera_wb: bool = True) -> np.ndarray:
    """Decode a RAW file to uint8 RGB (HxWx3).

    half_size decodes at half resolution (fast previews). use_camera_wb
    applies the camera's recorded white balance, matching what a user sees
    in-camera; Lightroom's own default differs, so this is our documented
    choice, not a parity claim.
    """
    path = str(path)
    if not is_raw_path(path):
        raise ValueError(f"not a RAW extension: {path}")
    if not os.path.isfile(path):
        raise RawDecodeError(f"RAW file not found: {path}")
    try:
        import rawpy
    except ImportError as e:
        raise RawUnavailableError(
            "RAW support needs the optional 'rawpy' package (MIT; it bundles "
            "LibRaw under LGPL-2.1/CDDL-1.0). Install rawpy or convert the "
            "file to JPEG/TIFF first."
        ) from e
    if not os.path.exists(path):
        raise RawDecodeError(f"file not found: {path}")
    try:
        with rawpy.imread(path) as r:
            rgb = r.postprocess(
                use_camera_wb=use_camera_wb,
                half_size=half_size,
                output_bps=8,
            )
    except Exception as e:  # rawpy raises several LibRaw-backed error types
        raise RawDecodeError(
            f"LibRaw could not decode {os.path.basename(path)}: {e}"
        ) from e
    arr = np.asarray(rgb)
    if arr.ndim != 3 or arr.shape[2] != 3 or arr.dtype != np.uint8:
        raise RawDecodeError(
            f"unexpected decoded shape/dtype {arr.shape} {arr.dtype} for {os.path.basename(path)}"
        )
    return arr


def decode_raw_image(path, **kwargs) -> Image.Image:
    """Decode straight to the PIL Image the render pipeline consumes."""
    return Image.fromarray(decode_raw(path, **kwargs))


def raw_metadata(path) -> dict:
    """Small metadata record for the UI: sizes and black/white levels."""
    path = str(path)
    if not is_raw_path(path):
        raise ValueError(f"not a RAW extension: {path}")
    if not os.path.isfile(path):
        raise RawDecodeError(f"RAW file not found: {path}")
    try:
        import rawpy
    except ImportError as e:
        raise RawUnavailableError("rawpy not installed") from e
    try:
        with rawpy.imread(path) as r:
            s = r.sizes
            return {
                "raw_height": int(s.raw_height),
                "raw_width": int(s.raw_width),
                "height": int(s.height),
                "width": int(s.width),
                "black_level": int(r.black_level_per_channel[0])
                    if hasattr(r, "black_level_per_channel") else None,
                "white_level": int(r.white_level) if hasattr(r, "white_level") else None,
                "num_colors": int(r.num_colors),
            }
    except Exception as e:
        raise RawDecodeError(
            f"LibRaw could not read {os.path.basename(path)}: {e}"
        ) from e
