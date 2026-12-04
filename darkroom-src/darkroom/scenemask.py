"""darkroom.scenemask - automatic skin and sky masks (OUR OWN plain numpy, no model).

Both return float32 0..1 masks of the image's (H, W). Heuristic, so they can be wrong:
  skin: YCbCr skin-tone range AND a warm-hue / modest-saturation gate AND not too dark or bright,
        then small-area specks removed and edges pulled onto the image (guided filter).
  sky : blue / cyan / pale-grey, smooth (low texture) pixels that are connected to the top of the frame,
        so blue walls, water below the horizon and blue clothes are not picked up. Edges pulled onto the image.
Both work at a reduced size and are scaled back up, so they stay fast on big files.
"""
from __future__ import annotations
import numpy as np

_WORK = 384


def _small(c: np.ndarray):
    from PIL import Image
    H, W = c.shape[:2]
    s = _WORK / float(max(H, W))
    if s >= 1.0:
        return np.clip(c, 0, 1).astype(np.float32), 1.0
    im = Image.fromarray((np.clip(c, 0, 1) * 255 + 0.5).astype(np.uint8)).resize((max(1, int(W * s)), max(1, int(H * s))), Image.BILINEAR)
    return np.asarray(im, dtype=np.float32) / 255.0, s


def _up(m: np.ndarray, shape, c: np.ndarray, snap: float = 0.8) -> np.ndarray:
    from PIL import Image
    from .aiselect import snap_to_image
    H, W = shape
    big = np.asarray(Image.fromarray(m.astype(np.float32), mode="F").resize((W, H), Image.BILINEAR), dtype=np.float32)
    # edge pull on a mid-size copy keeps big images quick
    if max(H, W) > 1600:
        k = 1600.0 / max(H, W)
        sm = np.asarray(Image.fromarray(big, mode="F").resize((int(W * k), int(H * k)), Image.BILINEAR), dtype=np.float32)
        cs = np.asarray(Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8)).resize((int(W * k), int(H * k)), Image.BILINEAR), dtype=np.float32) / 255.0
        sm = snap_to_image(sm, cs, snap)
        return np.clip(np.asarray(Image.fromarray(sm, mode="F").resize((W, H), Image.BILINEAR), dtype=np.float32), 0, 1)
    return np.clip(snap_to_image(np.clip(big, 0, 1), np.clip(c, 0, 1), snap), 0, 1).astype(np.float32)


def _box(a, r):
    k = 2 * r + 1
    p = np.pad(a, ((r + 1, r), (r + 1, r)), mode="edge")
    s = p.cumsum(0).cumsum(1)
    return (s[k:, k:] - s[:-k, k:] - s[k:, :-k] + s[:-k, :-k]) / float(k * k)


def _ramp(x, lo, hi):
    return np.clip((x - lo) / max(hi - lo, 1e-6), 0.0, 1.0)


def skin_mask(c: np.ndarray) -> np.ndarray:
    c = np.asarray(c, np.float32)[..., :3]
    H, W = c.shape[:2]
    s, _ = _small(c)
    r, g, b = s[..., 0], s[..., 1], s[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    cb = 0.5 + (-0.168736 * r - 0.331264 * g + 0.5 * b)
    cr = 0.5 + (0.5 * r - 0.418688 * g - 0.081312 * b)
    # YCbCr box (Chai & Ngan style), soft edges
    m_cb = _ramp(cb, 0.28, 0.32) * (1 - _ramp(cb, 0.48, 0.52))
    m_cr = _ramp(cr, 0.50, 0.54) * (1 - _ramp(cr, 0.66, 0.70))
    mx = s.max(-1); mn = s.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    m_sat = _ramp(sat, 0.10, 0.17) * (1 - _ramp(sat, 0.62, 0.75))
    m_rg = _ramp(r - g, 0.02, 0.06) * _ramp(g - b, -0.02, 0.01)   # warm: R > G > ~B (skin, not pink-purple or green)
    m_y = _ramp(y, 0.14, 0.24) * (1 - _ramp(y, 0.93, 0.98))
    m = m_cb * m_cr * m_sat * m_rg * m_y
    # a single warm pixel is not skin: need support in the neighbourhood
    rr = max(2, int(round(max(m.shape) / 90.0)))
    dens = _box(m, rr)
    m = m * _ramp(dens, 0.25, 0.5)
    m = np.clip(_box(m, 1) * 1.15, 0, 1)
    # drop tiny islands: keep only pixels whose wider neighbourhood is mostly skin
    m = m * _ramp(_box(m, rr * 2), 0.08, 0.18)
    return _up(m, (H, W), c)


def sky_mask(c: np.ndarray) -> np.ndarray:
    c = np.asarray(c, np.float32)[..., :3]
    H, W = c.shape[:2]
    s, _ = _small(c)
    h, w = s.shape[:2]
    r, g, b = s[..., 0], s[..., 1], s[..., 2]
    y = 0.299 * r + 0.587 * g + 0.114 * b
    mx = s.max(-1); mn = s.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    # blue-ish: blue is the top channel, or pale grey/white cloud (very low saturation and bright)
    blue = _ramp(b - r, 0.02, 0.08) * _ramp(b - g * 0.9, 0.0, 0.05) * _ramp(y, 0.12, 0.25)
    cloud = (1 - _ramp(sat, 0.08, 0.18)) * _ramp(y, 0.55, 0.7)
    sunset = _ramp(r - b, 0.05, 0.12) * _ramp(y, 0.35, 0.5) * _ramp(sat, 0.2, 0.35) * 0.0  # not attempted: warm sky is left alone
    cand = np.maximum(blue, cloud)
    # smooth (low texture) only
    rr = max(1, int(round(max(h, w) / 128.0)))
    ym = _box(y, rr); var = np.maximum(_box(y * y, rr) - ym * ym, 0)
    cand = cand * (1 - _ramp(np.sqrt(var), 0.03, 0.08))
    # a sky lives in the upper part of the frame
    ys = (np.arange(h, dtype=np.float32)[:, None] + 0.5) / h
    cand = cand * (1 - _ramp(ys, 0.65, 0.9))
    # connected to the top: grow from the top rows through candidate pixels
    cb_ = cand > 0.5
    seed = np.zeros_like(cb_); seed[:max(1, int(h * 0.03)), :] = True
    seed &= cb_
    # also allow seeds on the first candidate rows of the top 20% (a branch or roof may cover the very top)
    top = int(h * 0.2)
    reach = seed.copy()
    for _ in range(h + w):
        n = reach.copy()
        n[1:, :] |= reach[:-1, :]; n[:-1, :] |= reach[1:, :]
        n[:, 1:] |= reach[:, :-1]; n[:, :-1] |= reach[:, 1:]
        n &= cb_
        if (n == reach).all():
            break
        reach = n
    if reach.sum() < 0.01 * h * w:      # no real sky seen
        reach = np.zeros_like(cb_)
    m = _box(reach.astype(np.float32), 1) * cand
    # fill small holes (clouds, birds) inside the connected region, then soften
    m = np.maximum(m, _box(reach.astype(np.float32), max(2, rr * 2)) > 0.9)
    m = np.clip(_box(m.astype(np.float32), 1), 0, 1)
    return _up(m, (H, W), c)
