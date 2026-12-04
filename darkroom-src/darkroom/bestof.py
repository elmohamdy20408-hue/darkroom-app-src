"""darkroom.bestof - find bursts (near-duplicate shots) in a folder and pick the best frame of each (OUR OWN, plain numpy).

Grouping: photos are sorted by capture time (file time as fallback) and name; neighbours join one group when their
small colour-and-structure signatures are close (same scene, a little movement is fine). A scene change starts a new group.
Best frame: focus (darkroom.cull sharpness, 90th percentile of tile detail), exposure (little clipping, mid mean luma)
and a small bonus for a fuller tonal range. Eyes / expressions are NOT judged (no face model), so it is a shortlist for
the photographer, not a verdict. Nothing is deleted or changed; the app only sets Pick / Reject flags on request.
"""
from __future__ import annotations
import os
import numpy as np
from PIL import Image

SIG = 24
SAME_BELOW = 0.30      # measured: same-scene frames (shifted, blurred, darkened) 0.09-0.19; different photos >= 0.36 (adjacent) and >= 0.62 (any pair)


def signature(img: Image.Image) -> np.ndarray:
    s = img.convert("RGB").resize((SIG, SIG), Image.BOX)
    a = np.asarray(s, np.float32) / 255.0
    a = a - a.mean(axis=(0, 1), keepdims=True) * 0.0
    return a


def _small(a: np.ndarray, n: int) -> np.ndarray:
    k = a.shape[0] // n
    return a[:n * k, :n * k].reshape(n, k, n, k, *a.shape[2:]).mean(axis=(1, 3))


def distance(a: np.ndarray, b: np.ndarray) -> float:
    """0 = same scene. Brightness and blur tolerant: a luma pattern at 12x12 (z-scored, so exposure and contrast changes
    cancel) plus a chromaticity layout at 6x6 (so a darker or brighter copy keeps the same colours)."""
    w = np.array([.299, .587, .114], np.float32)
    la, lb = _small(a @ w, 12), _small(b @ w, 12)
    za = (la - la.mean()) / (la.std() + 1e-3); zb = (lb - lb.mean()) / (lb.std() + 1e-3)
    structure = float(np.abs(za - zb).mean())
    ca, cb = _small(a, 6), _small(b, 6)
    ca = ca / (ca.sum(-1, keepdims=True) + 1e-3); cb = cb / (cb.sum(-1, keepdims=True) + 1e-3)
    colour = float(np.abs(ca - cb).mean())
    return structure * 0.7 + colour * 3.0 * 0.3


def exposure_score(img: Image.Image) -> float:
    g = np.asarray(img.convert("L").resize((256, 256), Image.BOX), np.float32) / 255.0
    clip_hi = float((g > 0.985).mean()); clip_lo = float((g < 0.015).mean())
    m = float(g.mean())
    off = max(0.0, abs(m - 0.45) - 0.12)                      # mean luma between ~0.33 and ~0.57 costs nothing
    rng = float(np.percentile(g, 98) - np.percentile(g, 2))
    return float(-(clip_hi + clip_lo) * 3.0 - off * 1.5 + 0.2 * min(rng, 1.0))


def frame_score(img: Image.Image, sharp: float) -> float:
    return float(np.log1p(max(sharp, 0.0)) / np.log(200.0) + exposure_score(img))


def group(paths, loader, sharp_fn, progress=None, same_below: float = SAME_BELOW):
    """paths -> list of groups: {"paths": [...], "best": path, "scores": {path: score}}. loader(path) -> PIL image."""
    def key(p):
        try: t = os.stat(p).st_mtime
        except OSError: t = 0.0
        return (t, os.path.basename(p))
    items = []
    n = len(paths)
    for i, p in enumerate(sorted(paths, key=key)):
        try:
            im = loader(p)
            items.append((p, signature(im), frame_score(im, sharp_fn(p, im))))
        except Exception:
            continue
        if progress: progress(i + 1, n)
    groups, cur = [], []
    for it in items:
        if cur and distance(cur[-1][1], it[1]) < same_below:
            cur.append(it)
        else:
            if cur: groups.append(cur)
            cur = [it]
    if cur: groups.append(cur)
    out = []
    for g in groups:
        sc = {p: s for p, _, s in g}
        out.append({"paths": [p for p, _, _ in g], "best": max(sc, key=sc.get), "scores": sc})
    return out
