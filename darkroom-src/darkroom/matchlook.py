"""matchlook.py - match the look of a reference photo on THIS photo (offline, measured, reviewable).

The reference and the photo are both measured with darkroom.auto_v2.analyze on a small probe. A coordinate search over a few
real develop sliders (exposure, contrast, highlights, shadows, saturation, vibrance, temperature, tint) renders the photo
and keeps the setting that moves its measured statistics closest to the reference's (tone percentiles, contrast spread,
saturation, colour balance). It does not copy pixels or content, only the grade. Candidates are guarded on the photo itself:
no meaningful new clipping or crushing, no flattening, no skin over-saturation. Two strengths are returned (full and 60%),
because a full match to a very different photo is often too much. Nothing is applied here; the GUI reviews and applies.

match_look(photo, reference, name="reference", progress=None, cancel=None)
    -> [{"index": -1, "name", "settings", "score", "reasons", "distance_before", "distance_after"}]  (best first)
distance(a, b) -> float   distance between two analyze() dicts on the matched statistics.
"""
from __future__ import annotations
import numpy as np
from PIL import Image
from . import lrrender
from .auto_v2 import analyze
from .lookpick import _probe, reasons

PROBE = 256
# (slider key, neutral value, lo, hi, step values tried per sweep)
PARAMS = (
    ("Exposure2012", 0.0, -2.0, 2.0, (-0.6, -0.3, -0.1, 0.1, 0.3, 0.6)),
    ("Contrast2012", 0.0, -60.0, 60.0, (-24, -12, -5, 5, 12, 24)),
    ("Highlights2012", 0.0, -80.0, 60.0, (-30, -15, -6, 6, 15, 30)),
    ("Shadows2012", 0.0, -60.0, 80.0, (-30, -15, -6, 6, 15, 30)),
    ("Saturation", 0.0, -60.0, 60.0, (-20, -10, -4, 4, 10, 20)),
    ("Vibrance", 0.0, -50.0, 60.0, (-20, -10, -4, 4, 10, 20)),
    ("Temperature", 6500.0, 4800.0, 8400.0, (-500, -250, -100, 100, 250, 500)),
    ("Tint", 0.0, -40.0, 40.0, (-12, -6, -2, 2, 6, 12)),
)


def _vec(a: dict) -> np.ndarray:
    cm = a["channel_means"]
    return np.array([a["luma_p01"], a["luma_p50"], a["luma_p98"], a["luma_std"], a["mean_saturation"],
                     cm[0] - cm[2], cm[1] - 0.5 * (cm[0] + cm[2])], dtype=np.float64)


_SCALE = np.array([0.04, 0.08, 0.06, 0.06, 0.08, 0.04, 0.03])


def distance(a: dict, b: dict) -> float:
    return float(np.linalg.norm((_vec(a) - _vec(b)) / _SCALE))


def _guard(before: dict, after: dict) -> bool:
    if after["highlight_clip_pct"] > before["highlight_clip_pct"] + 1.5:
        return False
    if after["shadow_clip_pct"] > before["shadow_clip_pct"] + 1.5:
        return False
    if after["luma_std"] < 0.06 or after["mean_saturation"] > 0.6:
        return False
    if after["noise_mad"] > before["noise_mad"] * 1.5 + 0.004:
        return False
    if before.get("skin_fraction", 0) > 0.05 and after.get("skin_fraction", 0) > 0.05 and after["skin_mean_sat"] > before["skin_mean_sat"] + 0.06:
        return False
    return True


def _small(img: Image.Image) -> Image.Image:
    p = img.convert("RGB")
    p.thumbnail((PROBE, PROBE), Image.BILINEAR)
    return p


def _settings(vals: dict) -> dict:
    return {k: v for k, v in vals.items() if abs(v - dict((p[0], p[1]) for p in PARAMS)[k]) > 1e-9}


def match_look(photo: Image.Image, reference: Image.Image, name: str = "reference", progress=None, cancel=None) -> list:
    probe = _small(photo)
    before = analyze(probe)
    target = analyze(_small(reference))
    d0 = distance(before, target)
    vals = {p[0]: p[1] for p in PARAMS}

    def cost(v):
        try:
            a = analyze(lrrender.render(probe, _settings(v)))
        except Exception:
            return 1e9, None
        c = distance(a, target)
        if not _guard(before, a):
            c += 50.0
        return c, a

    best, _ = cost(vals)
    total = 3 * len(PARAMS)
    done = 0
    for _sweep in range(3):
        for key, neutral, lo, hi, steps in PARAMS:
            if cancel and cancel():
                break
            cur = vals[key]
            local = (best, cur)
            for st in steps:
                cand = min(max(cur + st, lo), hi)
                if cand == cur:
                    continue
                v2 = dict(vals); v2[key] = cand
                c, _a = cost(v2)
                if c < local[0] - 1e-6:
                    local = (c, cand)
            best, vals[key] = local
            done += 1
            if progress:
                progress(done, total)
    out = []
    for pct in (100, 60):
        v = {p[0]: p[1] + (vals[p[0]] - p[1]) * pct / 100.0 for p in PARAMS}
        s = _settings(v)
        if not s:
            continue
        a = analyze(lrrender.render(probe, s))
        if not _guard(before, a):
            continue
        d1 = distance(a, target)
        if d1 >= d0:
            continue
        nm = "Match %s %d%%" % (name, pct)
        st = dict(s); st["internalName"] = nm; st["title"] = nm
        gain = (d0 - d1) / max(d0, 1e-6)
        rs = ["gets %d%% closer to the reference" % round(gain * 100)] + [r for r in reasons(before, a) if r != "balanced, no damage measured"][:2]
        out.append({"index": -1, "name": nm, "settings": st, "score": round(gain, 3), "reasons": rs[:3],
                    "distance_before": round(d0, 3), "distance_after": round(d1, 3)})
    out.sort(key=lambda c: -c["score"])
    return out
