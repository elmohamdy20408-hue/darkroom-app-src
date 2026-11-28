"""White balance eyedropper and clipping overlay helpers (r274).

solve(rgb) finds the Temperature (K) and Tint that make a sampled source colour neutral under
lrrender._white_balance (same model as the sliders, so the result is exactly what the sliders show).
"""
from __future__ import annotations
import numpy as np
from . import lrrender

TEMP_RANGE = (3500.0, 9500.0)   # the slider range (6500 +- 3000)
TINT_RANGE = (-150.0, 150.0)


def solve(rgb, temp_range=TEMP_RANGE, tint_range=TINT_RANGE):
    """rgb: three floats 0..1 (the colour that should become neutral). Returns (temp_K, tint, residual)
    where residual is the leftover channel spread after the correction (0 = perfectly neutral).
    Closed form for tint: lrrender adds tint/150*0.05 to R and B (half) and subtracts it from G."""
    r, g, b = [float(v) for v in rgb]
    if min(r, g, b) <= 1e-4:
        raise ValueError("sample too dark")
    if max(r, g, b) >= 0.985:
        raise ValueError("sample is clipped (pick a neutral that is not blown out)")
    ref = lrrender._kelvin_to_rgb(6500)
    ts = np.arange(temp_range[0], temp_range[1] + 1, 10.0)
    best = None
    for t in ts:
        m = ref / np.maximum(lrrender._kelvin_to_rgb(t), 1e-3)
        m = m / max(float(m[1]), 1e-6)
        d = r * m[0] - b * m[2]
        if best is None or abs(d) < best[0]:
            best = (abs(d), t, m)
    _, temp, m = best
    rr, gg, bb = r * m[0], g * m[1], b * m[2]
    shift = (gg - rr) / 1.5 if False else (gg - (rr + bb) / 2.0) / 1.5   # tint: R,B += s/2 ; G -= s
    tint = float(np.clip(shift / 0.05 * 150.0, *tint_range))
    s = tint / 150.0 * 0.05
    out = np.array([rr + s / 2, gg - s, bb + s / 2])
    return float(temp), tint, float(out.max() - out.min())


def sample(img, x, y, radius=3):
    """Mean RGB (0..1) of a (2r+1)^2 patch around normalised point (x, y) of a PIL image."""
    a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    h, w = a.shape[:2]
    cx, cy = min(max(int(x * w), 0), w - 1), min(max(int(y * h), 0), h - 1)
    p = a[max(cy - radius, 0):cy + radius + 1, max(cx - radius, 0):cx + radius + 1]
    return p.reshape(-1, 3).mean(0)


def clipping_overlay(arr, hi=0.992, lo=0.012):
    """arr float32 (h,w,3) 0..1 -> same image with blown highlights red and crushed shadows blue (preview only).
    A pixel is blown when any channel >= hi; crushed when all channels <= lo."""
    a = np.asarray(arr, dtype=np.float32)
    blown = (a >= hi).any(-1)
    crushed = (a <= lo).all(-1) & ~blown
    out = a.copy()
    out[blown] = (1.0, 0.0, 0.0)
    out[crushed] = (0.0, 0.25, 1.0)
    return out, float(blown.mean()), float(crushed.mean())
