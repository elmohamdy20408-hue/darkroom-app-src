"""localmask.py - local adjustment masks for Darkroom (feature batch R246).

Renders the local corrections the R246 parser keeps structured:
  settings["GradientBasedCorrections"]         -> masks What="Mask/Gradient"
  settings["CircularGradientBasedCorrections"] -> masks What="Mask/CircularGradient"
plus user-drawn brush strokes in OUR OWN stroke format (no preset in the
1,305-file qualification corpus carries brush corrections, so there is no
native brush format to honor yet).

Every transform is OUR OWN implementation with documented approximations;
no measured Lightroom parity is claimed. Coordinates are normalized 0..1
over the rendered image, origin top-left, x right, y down (Lightroom stores
mask coordinates in the upright image frame; we assume the image we render
IS the upright frame).
"""
from __future__ import annotations

from typing import Any, Callable

import numpy as np

# Local* field -> the global field name lrrender already implements.
# Modern (PV2012) names keep Lightroom's units; legacy names are documented
# approximations onto the PV2012 render stages.
LOCAL_MAP = {
    "LocalExposure2012": "Exposure2012",
    "LocalContrast2012": "Contrast2012",
    "LocalHighlights2012": "Highlights2012",
    "LocalShadows2012": "Shadows2012",
    "LocalWhites2012": "Whites2012",
    "LocalBlacks2012": "Blacks2012",
    "LocalClarity2012": "Clarity2012",
    "LocalDehaze": "Dehaze",
    "LocalLuminanceNoise": "LuminanceSmoothing",  # approx: our NR stage
}
# Legacy PV1-3 local fields are stored as normalized fractions (observed
# [-1, 1] across the whole qualification corpus). Each maps onto a global
# stage with a documented scale: percent fields x100, exposure (legacy range
# +/-4 stops) x4 stops.
LOCAL_MAP_LEGACY = {
    "LocalExposure": ("Exposure2012", 4.0),
    "LocalBrightness": ("Brightness", 100.0),
    "LocalContrast": ("Contrast", 100.0),
    "LocalClarity": ("Clarity", 100.0),
    "LocalSaturation": ("Saturation", 100.0),
    "LocalSharpness": ("Sharpness", 100.0),
}
# LocalTemperature / LocalTint get a documented WB approximation:
# local temp unit -> kelvin shift around neutral 6500K.
_LOCAL_TEMP_K_PER_UNIT = 20.0


def _grid(shape) -> tuple[np.ndarray, np.ndarray]:
    h, w = shape
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    # pixel centers in normalized coords
    return (xs + 0.5) / max(w, 1), (ys + 0.5) / max(h, 1)


def gradient_mask(shape, mask: dict[str, Any]) -> np.ndarray:
    """Linear ramp from the Zero point (no effect) to the Full point (full
    effect), clamped 0..1, scaled by MaskValue. OUR approximation of
    Lightroom's linear gradient."""
    x, y = _grid(shape)
    zx = float(mask.get("ZeroX", 0.0)); zy = float(mask.get("ZeroY", 0.0))
    fx = float(mask.get("FullX", zx)); fy = float(mask.get("FullY", zy))
    mv = float(mask.get("MaskValue", 1.0))
    dx, dy = fx - zx, fy - zy
    dd = dx * dx + dy * dy
    if dd < 1e-12:
        return np.full(shape, np.clip(mv, 0.0, 1.0), dtype=np.float32)
    t = ((x - zx) * dx + (y - zy) * dy) / dd
    return (np.clip(t, 0.0, 1.0) * np.clip(mv, 0.0, 1.0)).astype(np.float32)


def circular_gradient_mask(shape, mask: dict[str, Any]) -> np.ndarray:
    """Elliptical mask from Top/Bottom/Left/Right with a Feather falloff.
    Full effect inside the ellipse, linear falloff across a feather band
    whose width (in normalized-radius units) is Feather/100. Flipped=true
    inverts (effect outside). Angle/Midpoint/Roundness are parsed but not
    yet honored (documented approximation)."""
    x, y = _grid(shape)
    top = float(mask.get("Top", 0.0)); bottom = float(mask.get("Bottom", 1.0))
    left = float(mask.get("Left", 0.0)); right = float(mask.get("Right", 1.0))
    feather = float(mask.get("Feather", 50.0))
    mv = float(mask.get("MaskValue", 1.0))
    cx, cy = (left + right) / 2.0, (top + bottom) / 2.0
    rx = max(abs(right - left) / 2.0, 1e-6)
    ry = max(abs(bottom - top) / 2.0, 1e-6)
    r = np.sqrt(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2)
    w = max(feather, 1.0) / 100.0
    m = np.clip((1.0 + w - r) / w, 0.0, 1.0)
    if mask.get("Flipped") in (True, "true", "True", 1):
        m = 1.0 - m
    return (m * np.clip(mv, 0.0, 1.0)).astype(np.float32)


def brush_mask(shape, strokes: list[dict[str, Any]]) -> np.ndarray:
    """OUR OWN brush-stroke format (UI-drawn; no native preset format exists
    in the qualification corpus):
      {"points": [(x, y), ...], "radius": r, "feather": f, "flow": fl,
       "erase": bool}
    Coordinates normalized; radius normalized to the larger image dimension;
    feather 0..100 softens the disc edge; flow 0..100 scales strength; erase
    subtracts. Stamps combine with max (like repeated dab overlap)."""
    x, y = _grid(shape)
    scale = float(max(shape))
    m = np.zeros(shape, dtype=np.float32)
    for st in strokes:
        radius = max(float(st.get("radius", 0.05)), 1e-4)
        feather = max(float(st.get("feather", 50.0)), 0.0) / 100.0
        flow = float(st.get("flow", 100.0)) / 100.0
        erase = st.get("erase", False)
        stamp = np.zeros(shape, dtype=np.float32)
        for px, py in st.get("points", []):
            d = np.sqrt((x - float(px)) ** 2 + (y - float(py)) ** 2)
            edge = radius * (1.0 - 0.5 * feather)
            span = max(radius - edge, 1.0 / scale)
            disc = np.clip((radius - d) / span, 0.0, 1.0) if feather > 0 else (d <= radius).astype(np.float32)
            stamp = np.maximum(stamp, disc.astype(np.float32))
        stamp = stamp * np.clip(flow, 0.0, 1.0)
        m = np.clip(m - stamp, 0.0, 1.0) if erase else np.maximum(m, stamp)
    return m


def local_settings(corr: dict[str, Any]) -> dict[str, Any]:
    """Translate a correction's Local* fields into a global-name subset the
    lrrender stages understand. Zeros are dropped. LocalToningHue/Saturation
    and LocalMoire/LocalDefringe are parsed but not rendered yet (documented
    in lrpreset as local_adjustment_pending extras)."""
    out: dict[str, Any] = {}
    for lk, gk in LOCAL_MAP.items():
        v = corr.get(lk)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0:
            out[gk] = float(v)
    for lk, (gk, scale) in LOCAL_MAP_LEGACY.items():
        v = corr.get(lk)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0:
            out[gk] = float(v) * scale
    temp = corr.get("LocalTemperature")
    tint = corr.get("LocalTint")
    if (isinstance(temp, (int, float)) and temp) or (isinstance(tint, (int, float)) and tint):
        out["WhiteBalance"] = "Custom"
        if isinstance(temp, (int, float)) and temp:
            # LR direction: higher temp = warmer = higher kelvin. Legacy local
            # temp is a fraction too: x100 to slider units, then K per unit.
            out["Temperature"] = 6500.0 + float(temp) * 100.0 * _LOCAL_TEMP_K_PER_UNIT
        if isinstance(tint, (int, float)) and tint:
            out["Tint"] = float(tint) * 100.0
    return out


def correction_mask(shape, corr: dict[str, Any]) -> np.ndarray | None:
    masks = corr.get("CorrectionMasks")
    if not isinstance(masks, list) or not masks:
        return None
    combined = np.zeros(shape, dtype=np.float32)
    seen = False
    for m in masks:
        if not isinstance(m, dict):
            continue
        what = str(m.get("What", ""))
        if what == "Mask/Gradient":
            combined = np.maximum(combined, gradient_mask(shape, m))
            seen = True
        elif what == "Mask/CircularGradient":
            combined = np.maximum(combined, circular_gradient_mask(shape, m))
            seen = True
        # unknown mask kinds are skipped (never silently misapplied)
    return combined if seen else None


def luma_range_mask(c: np.ndarray, lo: float, hi: float, soft: float = 0.08) -> np.ndarray:
    """Luminance range mask (OUR OWN, Capture One "Luma Range" style): 1 where the
    pixel luma (Rec.709 weights on the array being edited) is inside [lo, hi],
    smooth ramps of width `soft` at both edges, 0 outside. lo/hi are 0..1.
    lo <= 0 and hi >= 1 returns all ones (no restriction)."""
    lo = float(np.clip(lo, 0.0, 1.0)); hi = float(np.clip(hi, 0.0, 1.0))
    if lo <= 0.0 and hi >= 1.0:
        return np.ones(c.shape[:2], dtype=np.float32)
    if hi < lo:
        lo, hi = hi, lo
    y = (0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]).astype(np.float32)
    soft = max(float(soft), 1e-3)
    up = np.ones_like(y) if lo <= 0.0 else np.clip((y - (lo - soft / 2)) / soft, 0.0, 1.0)
    dn = np.ones_like(y) if hi >= 1.0 else np.clip(((hi + soft / 2) - y) / soft, 0.0, 1.0)
    return (up * dn).astype(np.float32)


def apply_corrections(c: np.ndarray, settings: dict[str, Any],
                      apply_fn: Callable[[np.ndarray, dict], np.ndarray]) -> np.ndarray:
    """Composite every active local correction over the globally rendered
    float32 RGB array. apply_fn(base, subset) renders one local subset on the
    base (lrrender.apply_array_local). Standard compositing: the local render
    blends with the global render through the mask."""
    for family in ("GradientBasedCorrections", "CircularGradientBasedCorrections"):
        corrs = settings.get(family)
        if not isinstance(corrs, list):
            continue
        for corr in corrs:
            if not isinstance(corr, dict):
                continue
            if corr.get("CorrectionActive") in (False, "false", "False", 0):
                continue
            subset = local_settings(corr)
            if not subset:
                continue
            m = correction_mask(c.shape[:2], corr)
            if m is None:
                continue
            amount = float(corr.get("CorrectionAmount", 1.0))
            m = m * np.clip(amount, 0.0, 1.0)
            if "LumaRangeMin" in corr or "LumaRangeMax" in corr:  # our own extension fields (0..1)
                m = m * luma_range_mask(c, float(corr.get("LumaRangeMin", 0.0)), float(corr.get("LumaRangeMax", 1.0)))
            m = m[..., None]
            local = apply_fn(c.copy(), subset)
            c = c * (1.0 - m) + local * m
    return c


def apply_brush_correction(c: np.ndarray, strokes: list[dict[str, Any]],
                           subset: dict[str, Any],
                           apply_fn: Callable[[np.ndarray, dict], np.ndarray],
                           opacity: float = 1.0,
                           luma: tuple[float, float] | None = None) -> np.ndarray:
    """User-drawn brush: our stroke format + a global-name subset. `opacity`
    (0..1) scales the whole layer; `luma` (lo, hi) restricts it to a luminance
    range of the array being edited."""
    if not strokes or not subset:
        return c
    m = brush_mask(c.shape[:2], strokes) * float(np.clip(opacity, 0.0, 1.0))
    if luma is not None:
        m = m * luma_range_mask(c, luma[0], luma[1])
    m = m[..., None]
    local = apply_fn(c.copy(), subset)
    return c * (1.0 - m) + local * m
