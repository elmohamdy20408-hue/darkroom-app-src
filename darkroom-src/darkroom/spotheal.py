"""spotheal.py - spot removal (clone / heal) for Darkroom (feature batch R246).

OUR OWN implementation; no Lightroom code or parity claim. No preset in the
1,305-file qualification corpus carries RetouchAreas, so the native spot
format is parsed-and-kept by lrpreset but this engine drives the interactive
tool with our own spot dicts:

  {"x": cx, "y": cy, "radius": r,          # target disc, normalized coords
   "src_x": sx, "src_y": sy,               # source disc center (normalized)
   "mode": "heal" | "clone", "feather": f} # feather 0..100

clone: feathered copy of the source disc.
heal:  feathered copy, then source luminance/color is matched to the target
       boundary ring (mean-matched per channel) so the patch blends with its
       surroundings - our documented approximation of content-aware healing.
"""
from __future__ import annotations

from typing import Any

import numpy as np


def _disc(h: int, w: int, cx: float, cy: float, radius: float,
          feather: float) -> np.ndarray:
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xs + 0.5) / w - cx) ** 2 + ((ys + 0.5) / h - cy) ** 2)
    f = max(feather, 0.0) / 100.0
    edge = radius * (1.0 - 0.5 * f)
    span = max(radius - edge, 1.0 / max(h, w))
    return np.clip((radius - d) / span, 0.0, 1.0).astype(np.float32)


def _ring(h: int, w: int, cx: float, cy: float, radius: float) -> np.ndarray:
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xs + 0.5) / w - cx) ** 2 + ((ys + 0.5) / h - cy) ** 2)
    inner = max(radius * 1.05, radius + 1.0 / max(h, w))
    outer = radius * 1.6
    return ((d >= inner) & (d <= outer)).astype(np.float32)


def auto_source(c: np.ndarray, cx: float, cy: float, radius: float,
                search: float = 0.15, steps: int = 8) -> tuple[float, float]:
    """Pick a source disc near the target: the candidate ring position whose
    patch has the closest luminance level and the lowest texture (documented
    heuristic for a sensible UI default)."""
    h, w = c.shape[:2]
    y = c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722
    tgt_ring = _ring(h, w, cx, cy, radius) > 0
    tgt_mean = float(y[tgt_ring].mean()) if tgt_ring.any() else float(y.mean())
    best, best_cost = (cx + radius * 2.5, cy), float("inf")
    for i in range(steps):
        ang = 2 * np.pi * i / steps
        sx = cx + np.cos(ang) * search
        sy = cy + np.sin(ang) * search
        if not (radius < sx < 1 - radius and radius < sy < 1 - radius):
            continue
        disc = _disc(h, w, sx, sy, radius, 0.0) > 0.5
        if not disc.any():
            continue
        vals = y[disc]
        cost = abs(float(vals.mean()) - tgt_mean) + float(vals.std())
        if cost < best_cost:
            best, best_cost = (float(sx), float(sy)), cost
    return best


def apply_spot(c: np.ndarray, spot: dict[str, Any]) -> np.ndarray:
    """Apply one clone/heal spot to a float32 RGB array (0..1). Returns a new
    array; out-of-frame sources are clipped to the image. Work is restricted
    to a bounding box around the target+source discs (no full-frame grids)."""
    h, w = c.shape[:2]
    cx, cy = float(spot["x"]), float(spot["y"])
    radius = max(float(spot.get("radius", 0.03)), 1.0 / max(h, w))
    feather = float(spot.get("feather", 50.0))
    mode = str(spot.get("mode", "heal"))
    sx = float(spot.get("src_x", cx + radius * 2.5))
    sy = float(spot.get("src_y", cy))

    # window covering both discs plus the feather/ring margin (ring: 1.6r)
    ext = radius * 1.7
    x0 = max(int((min(cx, sx) - ext) * w), 0)
    x1 = min(int((max(cx, sx) + ext) * w) + 2, w)
    y0 = max(int((min(cy, sy) - ext) * h), 0)
    y1 = min(int((max(cy, sy) + ext) * h) + 2, h)
    sub = c[y0:y1, x0:x1]

    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dt = np.sqrt(((xs + 0.5) / w - cx) ** 2 + ((ys + 0.5) / h - cy) ** 2)
    f = max(feather, 0.0) / 100.0
    edge = radius * (1.0 - 0.5 * f)
    span = max(radius - edge, 1.0 / max(h, w))
    m = np.clip((radius - dt) / span, 0.0, 1.0).astype(np.float32)

    # source sampling coordinates, clipped inside the frame
    src_xs = np.clip((xs + (sx - cx) * w).astype(np.int32), 0, w - 1)
    src_ys = np.clip((ys + (sy - cy) * h).astype(np.int32), 0, h - 1)
    patch = c[src_ys, src_xs]

    if mode == "heal":
        inner = max(radius * 1.05, radius + 1.0 / max(h, w))
        ring = (dt >= inner) & (dt <= radius * 1.6)
        if ring.any():
            # per-channel mean match of patch boundary to target boundary:
            # sample the PATCH at the ring positions (the source content that
            # will sit at the boundary), not the ring shifted to src coords
            tgt_mean = sub[ring].mean(0)
            src_mean = patch[ring].mean(0)
            patch = patch + (tgt_mean - src_mean)

    out = sub * (1.0 - m[..., None]) + np.clip(patch, 0.0, 1.0) * m[..., None]
    result = c.copy()
    result[y0:y1, x0:x1] = out
    return result.astype(np.float32)


def _stroke_mask_bbox(h: int, w: int, strokes: list[dict[str, Any]]):
    """Same mask as localmask.brush_mask but computed only inside the bounding box of the
    dabs (a 24MP frame no longer builds full-frame grids per dab). Returns (mask, x0, y0, x1, y1)
    or None when the strokes cover nothing."""
    boxes = []
    for st in strokes:
        r = max(float(st.get("radius", 0.05)), 1e-4)
        for px, py in st.get("points", []):
            boxes.append(((float(px) - r) * w, (float(py) - r) * h, (float(px) + r) * w + 1, (float(py) + r) * h + 1))
    if not boxes:
        return None
    x0 = max(int(min(b[0] for b in boxes)) - 1, 0); y0 = max(int(min(b[1] for b in boxes)) - 1, 0)
    x1 = min(int(max(b[2] for b in boxes)) + 2, w); y1 = min(int(max(b[3] for b in boxes)) + 2, h)
    if x1 <= x0 or y1 <= y0:
        return None
    gx = ((np.arange(x0, x1, dtype=np.float32) + 0.5) / max(w, 1))[None, :]
    gy = ((np.arange(y0, y1, dtype=np.float32) + 0.5) / max(h, 1))[:, None]
    scale = float(max(h, w))
    m = np.zeros((y1 - y0, x1 - x0), np.float32)
    for st in strokes:
        radius = max(float(st.get("radius", 0.05)), 1e-4)
        feather = max(float(st.get("feather", 50.0)), 0.0) / 100.0
        flow = float(st.get("flow", 100.0)) / 100.0
        stamp = np.zeros_like(m)
        for px, py in st.get("points", []):
            wx0 = max(int((float(px) - radius) * w) - 1 - x0, 0); wx1 = min(int((float(px) + radius) * w) + 3 - x0, m.shape[1])
            wy0 = max(int((float(py) - radius) * h) - 1 - y0, 0); wy1 = min(int((float(py) + radius) * h) + 3 - y0, m.shape[0])
            if wx1 <= wx0 or wy1 <= wy0:
                continue
            d = np.sqrt((gx[:, wx0:wx1] - float(px)) ** 2 + (gy[wy0:wy1] - float(py)) ** 2)
            edge = radius * (1.0 - 0.5 * feather)
            span = max(radius - edge, 1.0 / scale)
            disc = np.clip((radius - d) / span, 0.0, 1.0) if feather > 0 else (d <= radius).astype(np.float32)
            win_ = stamp[wy0:wy1, wx0:wx1]
            np.maximum(win_, disc.astype(np.float32), out=win_)
        stamp *= np.clip(flow, 0.0, 1.0)
        m = np.clip(m - stamp, 0.0, 1.0) if st.get("erase", False) else np.maximum(m, stamp)
    return m, x0, y0, x1, y1


def apply_clone_brush(c: np.ndarray, spot: dict[str, Any]) -> np.ndarray:
    """Painted clone/heal brush: pixels under the stroke mask are replaced by the
    same image shifted by (dx, dy) (normalized), sampled from the pre-stroke
    image. mode "heal" mean-matches the patch to the stroke's feathered fringe per
    channel (our approximation, no content-aware claim; with feather 0 it equals clone).
    Work is limited to the stroke bounding box."""
    h, w = c.shape[:2]
    bm = _stroke_mask_bbox(h, w, spot.get("strokes", []))
    if bm is None:
        return c
    mm, x0, y0, x1, y1 = bm
    mm = mm * float(spot.get("opacity", 1.0))
    if not mm.any():
        return c
    gy, gx = np.mgrid[y0:y1, x0:x1]
    sx = np.clip(gx + int(round(float(spot.get("dx", 0.05)) * w)), 0, w - 1)
    sy = np.clip(gy + int(round(float(spot.get("dy", 0.0)) * h)), 0, h - 1)
    patch = c[sy, sx]
    sub = c[y0:y1, x0:x1]
    if str(spot.get("mode", "clone")) == "heal":
        core = mm > 0.5
        ring = (mm > 0) & ~core
        if core.any() and ring.any():
            patch = patch + (sub[ring].mean(0) - patch[ring].mean(0))
    out = c.copy()
    out[y0:y1, x0:x1] = sub * (1.0 - mm[..., None]) + np.clip(patch, 0.0, 1.0) * mm[..., None]
    return out.astype(np.float32)


def apply_spots(c: np.ndarray, spots: list[dict[str, Any]]) -> np.ndarray:
    for spot in spots:
        c = apply_clone_brush(c, spot) if spot.get("kind") == "brush" else apply_spot(c, spot)
    return c
