"""Lens correction (distortion, lateral chromatic aberration, vignetting) from the lensfun database.

Own numpy implementation of the lensfun models; lensfun code is not bundled. The data file
darkroom/data/lensfun-db.json.gz is the lensfun database (CC BY-SA 3.0), re-encoded unchanged.
Corrections run on the full-frame source before crop and all other edits.
"""
from __future__ import annotations
import gzip, json, re
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image

_DB = Path(__file__).resolve().parent / "data" / "lensfun-db.json.gz"


@lru_cache(maxsize=1)
def load_db() -> dict:
    with gzip.open(_DB, "rt", encoding="utf-8") as f:
        return json.load(f)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def exif_info(img: Image.Image) -> dict:
    """make, model, lens, focal (mm), aperture from EXIF, '' / 0 when absent."""
    out = {"make": "", "model": "", "lens": "", "focal": 0.0, "aperture": 0.0, "distance": 0.0}
    try:
        ex = img.getexif()
        sub = ex.get_ifd(0x8769) if hasattr(ex, "get_ifd") else {}
    except Exception:
        return out
    def _f(v):
        try: return float(v)
        except Exception: return 0.0
    out["make"] = str(ex.get(0x010F, "") or "").strip("\x00 ")
    out["model"] = str(ex.get(0x0110, "") or "").strip("\x00 ")
    out["lens"] = str(sub.get(0xA434, "") or "").strip("\x00 ")
    out["focal"] = _f(sub.get(0x920A, 0))
    out["aperture"] = _f(sub.get(0x829D, 0))
    out["distance"] = _f(sub.get(0x9206, 0))
    return out


def find_camera(make: str, model: str):
    nm, nk = _norm(model), _norm(make)
    if not nm:
        return None
    best = None
    for c in load_db()["cameras"]:
        if _norm(c[1]) == nm and (not nk or _norm(c[0]).split(" ")[0] in nk or nk.split(" ")[0] in _norm(c[0])):
            return c
        if best is None and _norm(c[1]) == nm:
            best = c
    return best


def find_lens(lens_model: str, crop: float | None = None):
    """Exact (normalised) model match. Returns the lens entry, or None. No fuzzy guessing."""
    n = _norm(lens_model)
    if not n:
        return None
    hits = [l for l in load_db()["lenses"] if _norm(l[1]) == n]
    if not hits:
        return None
    if crop:
        hits.sort(key=lambda l: abs(l[3] - crop))
    return hits[0]


def profile_for(img: Image.Image):
    """(camera, lens, exif) when the EXIF names a camera and lens in the database; else None."""
    e = exif_info(img)
    cam = find_camera(e["make"], e["model"])
    if cam is None:
        return None
    lens = find_lens(e["lens"], cam[3])
    if lens is None:
        return None
    return cam, lens, e


def lens_list():
    return [f"{l[0]} {l[1]}".strip() for l in load_db()["lenses"]]


def _interp(rows, focal, nparams):
    """Linear interpolation across focal length (clamped at the ends). rows: [focal, model, p...]."""
    rows = sorted(rows, key=lambda r: r[0])
    model = rows[0][1]
    rows = [r for r in rows if r[1] == model]
    fs = np.array([r[0] for r in rows])
    ps = np.array([r[2:2 + nparams] for r in rows], dtype=np.float64)
    return model, [float(np.interp(focal, fs, ps[:, i])) for i in range(nparams)]


def _dist_ratio(ru, model, p):
    """Rd/Ru for destination radius ru (lensfun: source radius = ru * ratio)."""
    if model == 3:
        a, b, c = p
        return a * ru ** 3 + b * ru ** 2 + c * ru + 1 - a - b - c
    if model == 1:
        k1 = p[0]
        return 1 - k1 + k1 * ru ** 2
    k1, k2 = p
    return 1 + k1 * ru ** 2 + k2 * ru ** 4


def _unit(w, h, lens, cam_crop):
    """Radius unit in pixels. Fitted against lensfun's own output (0.03 px mean, 3:2, 4:3, 1:1, portrait):
    half the diagonal over sqrt(1 + lens_aspect^2), scaled by lens crop / camera crop."""
    ar = lens[7] if len(lens) > 7 else 1.5
    return np.hypot(w, h) / 2.0 / np.sqrt(1.0 + ar * ar) * (lens[3] / cam_crop)


def source_maps(lens, cam_crop, w, h, focal, want_dist=True, want_tca=True):
    """Per-channel source coordinates (3, h, w, 2 as x,y) for every destination pixel."""
    cx, cy = w / 2.0, h / 2.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    N = _unit(w, h, lens, cam_crop)
    dx, dy = (xx - cx) / N, (yy - cy) / N
    ru = np.hypot(dx, dy)
    if want_dist and lens[4]:
        model, p = _interp(lens[4], focal, {3: 3, 1: 1, 2: 2}[lens[4][0][1]])
        r = _dist_ratio(ru, model, p)
        dx, dy = dx * r, dy * r
    chans = []
    for ch in range(3):
        sx, sy = dx, dy
        if want_tca and lens[5] and ch != 1:
            rr = np.hypot(sx, sy)
            tmodel = lens[5][0][1]
            if tmodel == 1:
                _, q = _interp(lens[5], focal, 2)
                k = q[0] if ch == 0 else q[1]
            else:
                _, q = _interp(lens[5], focal, 6)
                vr, vb, br, bb, cr, cb = q
                v, b, c = (vr, br, cr) if ch == 0 else (vb, bb, cb)
                k = b * rr ** 2 + c * rr + v
            sx, sy = sx * k, sy * k
        chans.append(np.stack([cx + sx * N, cy + sy * N], -1))
    return chans


def vignette_gain(lens, cam_crop, w, h, focal, aperture, distance=1000.0):
    """Gain map (h, w) that multiplies linear light to undo vignetting (1/C)."""
    rows = lens[6]
    if not rows:
        return None
    arr = np.array(rows, dtype=np.float64)
    # nearest aperture (in stops), then nearest distance (log), then linear across focal
    ap = aperture if aperture > 0 else float(np.median(arr[:, 1]))
    stops = np.log2(arr[:, 1] / ap)
    sel = arr[np.abs(stops) <= np.abs(stops).min() + 1e-9]
    d = max(distance, 0.1)
    dl = np.abs(np.log(sel[:, 2]) - np.log(d))
    sel = sel[dl <= dl.min() + 1e-9]
    fs = np.unique(sel[:, 0])
    k = [float(np.interp(focal, sel[sel[:, 0] == f][0:1, 0] if False else fs,
                         [sel[sel[:, 0] == f][0, 3 + i] for f in fs])) for i in range(3)]
    cx, cy = w / 2.0, h / 2.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    N = np.hypot(w, h) / 2.0 * (lens[3] / cam_crop)
    r2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / N ** 2
    C = 1 + k[0] * r2 + k[1] * r2 ** 2 + k[2] * r2 ** 3
    return 1.0 / np.maximum(C, 0.05)


def find_lens_by_key(key: str):
    for l in load_db()["lenses"]:
        if f"{l[0]}|{l[1]}" == key:
            return l
    return None


def auto_spec(img: Image.Image) -> dict | None:
    """Settings for a photo whose EXIF matches the database, else None (nothing is guessed)."""
    pr = profile_for(img)
    if pr is None:
        return None
    cam, lens, e = pr
    if e["focal"] <= 0:
        return None
    return {"lens_on": 1, "lens_key": f"{lens[0]}|{lens[1]}", "lens_f": e["focal"], "lens_ap": e["aperture"],
            "lens_dist": e["distance"] or 1000.0, "lens_crop": cam[3],
            "lens_do_dist": 1, "lens_do_ca": 1, "lens_do_vig": 1}


def _srgb_to_lin(a):
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def _lin_to_srgb(a):
    a = np.clip(a, 0, 1)
    return np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055)


def apply_array(c: np.ndarray, s: dict) -> np.ndarray:
    """c: float32 (h, w, 3) in 0..1 sRGB. Returns the corrected array (same shape), or c when s does nothing."""
    if not s.get("lens_on"):
        return c
    lens = find_lens_by_key(str(s.get("lens_key", "")))
    if lens is None:
        return c
    h, w = c.shape[:2]
    crop = float(s.get("lens_crop") or lens[3])
    focal = float(s.get("lens_f") or 0)
    if focal <= 0:
        return c
    do_d, do_c, do_v = (bool(s.get("lens_do_dist", 1)), bool(s.get("lens_do_ca", 1)), bool(s.get("lens_do_vig", 1)))
    out = c
    if do_v and lens[6]:
        g = vignette_gain(lens, crop, w, h, focal, float(s.get("lens_ap") or 0), float(s.get("lens_dist") or 1000.0))
        if g is not None:
            out = _lin_to_srgb(_srgb_to_lin(out) * g[..., None].astype(np.float32)).astype(np.float32)
    geo = (do_d and bool(lens[4])) or (do_c and bool(lens[5]))
    if geo:
        from scipy.ndimage import map_coordinates
        res = np.empty_like(out)
        band = max(32, int(2_000_000 // max(w, 1)))
        for y0 in range(0, h, band):
            y1 = min(h, y0 + band)
            maps = _band_maps(lens, crop, w, h, focal, y0, y1, do_d, do_c)
            for ch in range(3):
                m = maps[ch]
                res[y0:y1, :, ch] = map_coordinates(out[..., ch], [m[..., 1], m[..., 0]], order=1, mode="nearest")
        out = res
    return out


def _band_maps(lens, cam_crop, w, h, focal, y0, y1, do_d, do_c):
    """source_maps restricted to rows y0:y1 (keeps memory flat on large photos)."""
    cx, cy = w / 2.0, h / 2.0
    yy, xx = np.mgrid[y0:y1, 0:w].astype(np.float64)
    N = _unit(w, h, lens, cam_crop)
    dx, dy = (xx - cx) / N, (yy - cy) / N
    if do_d and lens[4]:
        model, p = _interp(lens[4], focal, {3: 3, 1: 1, 2: 2}[lens[4][0][1]])
        r = _dist_ratio(np.hypot(dx, dy), model, p)
        dx, dy = dx * r, dy * r
    chans = []
    for ch in range(3):
        sx, sy = dx, dy
        if do_c and lens[5] and ch != 1:
            rr = np.hypot(sx, sy)
            if lens[5][0][1] == 1:
                _, q = _interp(lens[5], focal, 2)
                k = q[0] if ch == 0 else q[1]
            else:
                _, q = _interp(lens[5], focal, 6)
                vr, vb, br, bb, cr, cb = q
                v, b, c_ = (vr, br, cr) if ch == 0 else (vb, bb, cb)
                k = b * rr ** 2 + c_ * rr + v
            sx, sy = sx * k, sy * k
        chans.append(np.stack([cx + sx * N, cy + sy * N], -1))
    return chans


def apply(img: Image.Image, s: dict) -> Image.Image:
    if not s.get("lens_on"):
        return img
    c = np.asarray(img.convert("RGB")).astype(np.float32) / 255.0
    o = apply_array(c, s)
    if o is c:
        return img
    return Image.fromarray((np.clip(o, 0, 1) * 255 + 0.5).astype(np.uint8))
