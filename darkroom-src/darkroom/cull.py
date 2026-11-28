"""Culling helpers (r274): focus-sharpness score and a persistent per-photo score cache.

score = 90th percentile of the local (tile) Laplacian variance of the photo downscaled to 1000 px on the long edge, after a light
1 px blur so sensor noise is not read as detail. Taking a high percentile of tiles, not the whole-frame mean, means a sharp
subject with a soft background still scores as sharp. Lower = softer. The threshold is calibrated on blurred copies (see
qa/tests/cull_test.py) and on the two sample wedding photos; it is a flag for the photographer, never an automatic reject.
"""
from __future__ import annotations
import json, os, tempfile
import numpy as np
from PIL import Image
from . import projects

WORK = 1000
SOFT_BELOW = 15.0   # blurred copies of the two sample photos: sharp 100-196; Gaussian blur radius 3 px at 1000 px = 13-19; 5 px = 3-4


def sharpness(img: Image.Image) -> float:
    from scipy.ndimage import gaussian_filter
    g = img.convert("L")
    if max(g.size) > WORK:
        r = WORK / max(g.size)
        g = g.resize((max(8, int(g.width * r)), max(8, int(g.height * r))), Image.LANCZOS)
    a = gaussian_filter(np.asarray(g, dtype=np.float32), 1.0)
    lap = (a[1:-1, :-2] + a[1:-1, 2:] + a[:-2, 1:-1] + a[2:, 1:-1] - 4 * a[1:-1, 1:-1])
    h, w = lap.shape
    ty, tx = max(h // 8, 1), max(w // 8, 1)
    vs = [float(lap[y:y + ty, x:x + tx].var()) for y in range(0, h - ty + 1, ty) for x in range(0, w - tx + 1, tx)]
    return float(np.percentile(vs, 90)) if vs else 0.0


def is_soft(score: float) -> bool:
    return score < SOFT_BELOW


def _file():
    return projects.store_dir() / "sharpness.json"


def _read() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("items"), dict):
            return d
    except Exception:
        pass
    return {"items": {}}


def cached(path):
    """Cached score for the photo if the file is unchanged (size + mtime), else None."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    e = _read()["items"].get(os.path.abspath(str(path)))
    if e and e.get("size") == st.st_size and abs(e.get("mtime", 0) - st.st_mtime) < 1e-3:
        return float(e["score"])
    return None


def score_for(path, loader) -> float:
    """Cached score, else load with loader(path) (a PIL image), score, store."""
    c = cached(path)
    if c is not None:
        return c
    s = sharpness(loader(path))
    st = os.stat(path)
    d = _read(); d["items"][os.path.abspath(str(path))] = {"score": s, "size": st.st_size, "mtime": st.st_mtime}
    f = _file()
    fd, tmp = tempfile.mkstemp(prefix="sharp.", dir=str(f.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h)
    os.replace(tmp, f)
    return s
