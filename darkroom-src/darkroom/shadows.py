"""darkroom.shadows - built-in shadow overlay set (window / blind / palm / leaf / beam shadows).

Each bundled file is the alpha channel of a transparent black shadow PNG (8-bit grey, 2000x1124). A shadow is laid over the photo with a MULTIPLY blend:
    out = base * (1 - alpha * opacity * (1 - tint))     (tint = shadow colour 0..1, default black 0, so this is base * (1 - alpha * opacity))
The shadow is scaled to cover the photo (scale 1.0), then scaled further by `scale`, moved by x / y (percent of the photo size) and blended at `opacity`.
State is a plain dict stored in the edit sidecar under local["shadow"]:  {"id": "012", "opacity": 0.6, "scale": 1.0, "x": 0.0, "y": 0.0}  ("id" empty = no shadow).
"""
from __future__ import annotations

import functools
from pathlib import Path

import numpy as np
from PIL import Image

DEFAULTS = {"id": "", "opacity": 0.6, "scale": 1.0, "x": 0.0, "y": 0.0}
LIMITS = {"opacity": (0.0, 1.0), "scale": (0.5, 3.0), "x": (-100.0, 100.0), "y": (-100.0, 100.0)}


def shadow_dir() -> Path:
    return Path(__file__).resolve().parent / "assets" / "shadows"


def list_ids() -> list[str]:
    d = shadow_dir()
    return sorted(p.stem for p in d.glob("*.png")) if d.is_dir() else []


def sanitize(state) -> dict:
    """A well-formed state dict from anything (sidecar content may be old, hand-edited or corrupt)."""
    out = dict(DEFAULTS)
    if isinstance(state, dict):
        sid = state.get("id", "")
        out["id"] = sid if isinstance(sid, str) and sid in set(list_ids()) else ""
        for k, (lo, hi) in LIMITS.items():
            try:
                v = float(state.get(k, DEFAULTS[k]))
                if v == v:                       # not NaN
                    out[k] = min(hi, max(lo, v))
            except (TypeError, ValueError):
                pass
    return out


@functools.lru_cache(maxsize=6)
def load_alpha(sid: str) -> Image.Image:
    p = shadow_dir() / (sid + ".png")
    im = Image.open(p); im.load()
    return im.convert("L")


@functools.lru_cache(maxsize=128)
def thumbnail(sid: str, size: tuple = (96, 54)) -> Image.Image:
    """Preview tile: the shadow as dark on a light sheet, so the pattern is visible without a photo."""
    a = load_alpha(sid).resize(size, Image.BILINEAR)
    arr = 235.0 * (1.0 - np.asarray(a, dtype=np.float32) / 255.0)
    return Image.fromarray(np.clip(arr + 0.5, 0, 255).astype(np.uint8), "L").convert("RGB")


def alpha_for(size: tuple, state: dict) -> np.ndarray | None:
    """Float32 (H, W) shadow alpha 0..1 laid out for a photo of `size` (W, H), including scale, offset and opacity. None when no shadow is active."""
    s = sanitize(state)
    if not s["id"] or s["opacity"] <= 0.0:
        return None
    W, H = int(size[0]), int(size[1])
    a = load_alpha(s["id"]); sw, sh = a.size
    k = max(W / sw, H / sh) * s["scale"]
    tw, th = max(1, int(round(sw * k))), max(1, int(round(sh * k)))
    # resize only the part that can be visible (keeps a 3x zoom on a large photo cheap)
    ox = int(round((W - tw) / 2 + s["x"] / 100.0 * W)); oy = int(round((H - th) / 2 + s["y"] / 100.0 * H))
    x0, y0, x1, y1 = max(0, -ox), max(0, -oy), min(tw, W - ox), min(th, H - oy)
    canvas = np.zeros((H, W), dtype=np.float32)
    if x1 > x0 and y1 > y0:
        sx0, sy0, sx1, sy1 = x0 / k, y0 / k, x1 / k, y1 / k
        part = a.resize((x1 - x0, y1 - y0), Image.BILINEAR, box=(sx0, sy0, sx1, sy1))
        canvas[oy + y0: oy + y1, ox + x0: ox + x1] = np.asarray(part, dtype=np.float32) / 255.0
    return canvas * s["opacity"]


def apply(img: Image.Image, state) -> Image.Image:
    """Multiply the shadow onto `img` (PIL RGB/RGBA). Returns `img` itself when no shadow is active."""
    al = alpha_for(img.size, state)
    if al is None:
        return img
    rgba = img.mode == "RGBA"
    base = img.convert("RGBA") if rgba else img.convert("RGB")
    arr = np.asarray(base, dtype=np.float32)
    arr[..., :3] *= (1.0 - al)[..., None]
    out = Image.fromarray(np.clip(arr + 0.5, 0, 255).astype(np.uint8), "RGBA" if rgba else "RGB")
    return out
