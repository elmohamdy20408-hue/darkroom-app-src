"""darkroom.maskops - non-AI mask building blocks (OUR OWN code, plain numpy; the "ai" kind only decodes a stored map).

Masks are float32 arrays in 0..1 with the image's (H, W) shape. Specs are plain dicts so
they can be saved in a project sidecar:

    {"kind": "linear",   "ZeroX":..,"ZeroY":..,"FullX":..,"FullY":..}      (localmask.gradient_mask)
    {"kind": "radial",   "Top":..,"Bottom":..,"Left":..,"Right":..,"Feather":0..100,"Invert":bool}
    {"kind": "luminosity","lo":0..1,"hi":0..1,"soft":0..1}
    {"kind": "ai",       "lr": <base64 low-res map>, "lw":int, "lh":int}  (AI select, darkroom.aiselect; decoding needs no model)
    {"kind": "color",    "hue":0..360,"hue_range":deg,"sat_min":0..1,"sat_max":0..1,"soft":deg}
    {"kind": "skin"|"hair"|"clothes"|"sky"}  (learned masks, darkroom.aimask: MediaPipe selfie multiclass,
                                            bundled; U^2-Net skyseg fetched once with a sha256 check)
    each spec may carry "op": "add" (default, union), "subtract", "intersect"  and "invert": bool

`build_mask(c, specs)` folds the specs in order. The first spec starts from an empty mask
(add) or from all ones (intersect/subtract on nothing is treated as starting from ones only
for "intersect"/"subtract" when it is the first spec, so a lone subtract gives ones minus mask).
"""
from __future__ import annotations
from typing import Any
import numpy as np
from . import localmask


def _hsv(c: np.ndarray):
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx = np.max(c, axis=-1); mn = np.min(c, axis=-1); d = mx - mn
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    h = np.zeros_like(mx)
    dd = np.maximum(d, 1e-6)
    h = np.where(mx == r, ((g - b) / dd) % 6.0, h)
    h = np.where((mx == g) & (mx != r), (b - r) / dd + 2.0, h)
    h = np.where((mx == b) & (mx != r) & (mx != g), (r - g) / dd + 4.0, h)
    h = np.where(d < 1e-6, 0.0, h) * 60.0
    return h.astype(np.float32), s.astype(np.float32), mx.astype(np.float32)


def color_range_mask(c: np.ndarray, hue: float, hue_range: float = 20.0,
                     sat_min: float = 0.0, sat_max: float = 1.0, soft: float = 10.0) -> np.ndarray:
    """1 where the pixel hue is within +-hue_range degrees of `hue` (circular distance) and
    its saturation is inside [sat_min, sat_max]; linear ramps of width `soft` (degrees for hue,
    soft/360 for saturation) at the edges. Near-greys (saturation < ~6%) never match, because their hue is undefined."""
    h, s, _ = _hsv(np.clip(c, 0.0, 1.0).astype(np.float32))
    dh = np.abs((h - float(hue) + 180.0) % 360.0 - 180.0)
    soft = max(float(soft), 1e-3)
    mh = np.clip((float(hue_range) + soft / 2 - dh) / soft, 0.0, 1.0)
    mh = mh * np.clip(s / 0.06, 0.0, 1.0)   # hue is undefined for greys: fade out below ~6% saturation
    ss = soft / 360.0 * 2.0
    lo, hi = float(sat_min), float(sat_max)
    ms = np.ones_like(s)
    if lo > 0.0:
        ms = ms * np.clip((s - (lo - ss / 2)) / ss, 0.0, 1.0)
    if hi < 1.0:
        ms = ms * np.clip(((hi + ss / 2) - s) / ss, 0.0, 1.0)
    return (mh * ms).astype(np.float32)


def spec_mask(c: np.ndarray, spec: dict[str, Any]) -> np.ndarray:
    shape = c.shape[:2]
    kind = spec.get("kind")
    if kind == "linear":
        m = localmask.gradient_mask(shape, spec)
    elif kind == "radial":
        m = localmask.circular_gradient_mask(shape, spec)
    elif kind == "luminosity":
        m = localmask.luma_range_mask(c, float(spec.get("lo", 0.0)), float(spec.get("hi", 1.0)), float(spec.get("soft", 0.08)))
    elif kind == "color":
        m = color_range_mask(c, float(spec.get("hue", 0.0)), float(spec.get("hue_range", 20.0)),
                             float(spec.get("sat_min", 0.0)), float(spec.get("sat_max", 1.0)), float(spec.get("soft", 10.0)))
    elif kind in ("skin", "sky", "hair", "clothes"):
        from . import aimask
        if not aimask.onnx_available():
            raise RuntimeError("the learned %s mask needs onnxruntime (it ships with Darkroom)" % kind)
        if kind == "sky":
            m = aimask.sky_mask(c)            # raises aimask.NeedsDownload when the model has not been fetched yet
        else:
            m = aimask.person_masks(c)[kind]
    elif kind == "ai":
        from . import aiselect
        m = aiselect.spec_to_mask(spec, shape, c)
    else:
        raise ValueError("unknown mask kind %r" % (kind,))
    if spec.get("invert"):
        m = 1.0 - m
    return np.clip(m, 0.0, 1.0).astype(np.float32)


def build_mask(c: np.ndarray, specs: list[dict[str, Any]]) -> np.ndarray:
    """Fold specs in order: add = max (union), subtract = m * (1 - x), intersect = m * x."""
    shape = c.shape[:2]
    m = None
    for sp in specs:
        x = spec_mask(c, sp)
        op = sp.get("op", "add")
        if op not in ("add", "subtract", "intersect"):
            raise ValueError("unknown mask op %r" % (op,))
        if m is None:
            m = np.zeros(shape, np.float32) if op == "add" else np.ones(shape, np.float32)
        if op == "add":
            m = np.maximum(m, x)
        elif op == "subtract":
            m = m * (1.0 - x)
        else:
            m = m * x
    return m if m is not None else np.zeros(shape, np.float32)


def apply_masked(c: np.ndarray, specs: list[dict[str, Any]], subset: dict[str, Any], apply_fn,
                 opacity: float = 1.0) -> np.ndarray:
    """Render `subset` (global-name settings) through apply_fn and blend it in through build_mask."""
    if not specs or not subset:
        return c
    m = (build_mask(c, specs) * float(np.clip(opacity, 0.0, 1.0)))[..., None]
    local = apply_fn(c.copy(), subset)
    return c * (1.0 - m) + local * m
