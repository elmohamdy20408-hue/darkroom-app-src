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
    # r279: the sliders now use the Bradford/linear-light model (colorlab.wb_matrix), so solve against that same
    # matrix: search (temp, tint) for the pair that leaves the sampled colour with equal linear R, G, B.
    from . import colorlab
    lin = colorlab.srgb_to_lin(np.array([r, g, b], np.float32))

    def spread(T, ti):
        o = colorlab.wb_matrix(T, ti) @ lin
        return float(abs(o[0] - o[1]) + abs(o[2] - o[1])) / max(float(o[1]), 1e-6)

    best = (1e9, 6500.0, 0.0)
    for T in np.arange(temp_range[0], temp_range[1] + 1, 100.0):
        for ti in np.arange(tint_range[0], tint_range[1] + 1, 6.0):
            e = spread(T, ti)
            if e < best[0]:
                best = (e, float(T), float(ti))
    e, T0, t0 = best
    for step_T, step_t in ((50.0, 3.0), (10.0, 1.0), (2.0, 0.2)):
        for T in np.arange(max(temp_range[0], T0 - 2 * step_T * 5), min(temp_range[1], T0 + 2 * step_T * 5) + 1e-6, step_T):
            for ti in np.arange(max(tint_range[0], t0 - 10 * step_t), min(tint_range[1], t0 + 10 * step_t) + 1e-6, step_t):
                e2 = spread(T, ti)
                if e2 < e:
                    e, T0, t0 = e2, float(T), float(ti)
    o = colorlab.lin_to_srgb(np.clip(colorlab.wb_matrix(T0, t0) @ lin, 0, None))
    return float(T0), float(t0), float(o.max() - o.min())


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
