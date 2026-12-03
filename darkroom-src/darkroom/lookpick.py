"""lookpick.py - pick or invent the right look for THIS photo (offline, measured).

The app measures the open photo with darkroom.auto_v2 (exposure, haze, noise,
skin share, saturation - documented statistics, no "AI" claims), renders every
candidate grade on the photo itself and scores it with auto_v2.score_render
(clipping, contrast, noise amplification and skin oversaturation penalties).
Nothing is applied here; the GUI reviews and applies. Everything runs on the
machine, no upload, no service. Deterministic for a given photo and library.

Public:
    pick_for_photo(image, presets, top=3, progress=None, cancel=None)
        presets: [(name, settings)]. Renders each on a downscaled probe of the
        photo and returns the best:
        [{"index", "name", "settings", "score", "reasons"}]  (index = position
        in the input list, so the caller can map back to its own rows).
    invent_for_photo(image, count=24, seed=None, taken_names=(), top=3, ...)
        Samples darkroom.lookgen candidates, keeps only grades that are
        undamaged ON THIS PHOTO, names them uniquely and returns the best as
        new looks, same dict shape (index = -1).
    reasons(before, after) -> list[str]   (short measured facts, English)
"""
from __future__ import annotations
import hashlib
import numpy as np
from PIL import Image
from . import lrrender, lookgen
from . import taste as _taste
from .auto_v2 import analyze, score_render

PROBE = 384


def _probe(image: Image.Image) -> Image.Image:
    p = image.convert("RGB")
    p.thumbnail((PROBE, PROBE), Image.BILINEAR)
    return p


def reasons(before: dict, after: dict) -> list[str]:
    """Short measured facts about what the grade did on this photo (English;
    preset names are English in the library already). At most three."""
    out = []
    dl = after["luma_p50"] - before["luma_p50"]
    if dl > 0.02:
        out.append("brightens the frame")
    elif dl < -0.02:
        out.append("darker, low-key mood")
    if after["highlight_clip_pct"] <= before["highlight_clip_pct"] + 0.2 and after["shadow_clip_pct"] <= before["shadow_clip_pct"] + 0.2:
        out.append("keeps highlights and shadows clean")
    ds = after["mean_saturation"] - before["mean_saturation"]
    if ds > 0.02:
        out.append("richer colour")
    elif ds < -0.02:
        out.append("softer colour")
    db = (after["channel_means"][0] - after["channel_means"][2]) - (before["channel_means"][0] - before["channel_means"][2])
    if db > 0.01:
        out.append("warmer tones")
    elif db < -0.01:
        out.append("cooler tones")
    if before.get("skin_fraction", 0) > 0.05 and after.get("skin_fraction", 0) > 0.05 and after["skin_mean_sat"] <= before["skin_mean_sat"] + 0.01:
        out.append("protects skin tones")
    if not out:
        out.append("balanced, no damage measured")
    return out[:3]


def pick_for_photo(image: Image.Image, presets: list, top: int = 3, progress=None, cancel=None, taste=None) -> list:
    """Rank the given presets on THIS photo. presets: [(name, settings)]. taste: optional darkroom.taste profile (a bounded score nudge)."""
    probe = _probe(image)
    before = analyze(probe)
    scored = []
    total = len(presets)
    for i, (name, settings) in enumerate(presets):
        if cancel and cancel():
            break
        try:
            r = lrrender.render(probe, settings if settings else {})
            after = analyze(r)
            if not _undamaged_on_photo(before, after):
                continue        # damage guard (measured on this photo) applies to ranking too, not only to invented looks
            tb = _taste.bias(taste, _taste.vec(before, after)) if taste else 0.0
            rs = reasons(before, after)
            if tb > 0.1:
                rs = (rs + ["matches your taste"])[-3:] if len(rs) >= 3 else rs + ["matches your taste"]
            scored.append({"index": i, "name": name, "settings": settings,
                           "score": round(score_render(before, after) + tb, 3), "taste_bias": tb,
                           "reasons": rs})
        except Exception:
            continue        # an unrenderable preset simply never gets picked
        if progress:
            progress(i + 1, total)
    scored.sort(key=lambda c: -c["score"])
    return scored[:top]


def _undamaged_on_photo(before: dict, after: dict) -> bool:
    """Damage guard measured on the photo itself (not on synthetic charts):
    no meaningful new clipping, not flattened, not over-saturated."""
    if after["highlight_clip_pct"] > before["highlight_clip_pct"] + 1.5:
        return False
    if after["shadow_clip_pct"] > before["shadow_clip_pct"] + 1.5:
        return False
    if after["luma_std"] < 0.06:
        return False
    if after["mean_saturation"] > 0.6:
        return False
    if after["noise_mad"] > before["noise_mad"] * 1.5 + 0.004:
        return False
    return True


def invent_for_photo(image: Image.Image, count: int = 24, seed: int | None = None,
                     taken_names=(), top: int = 3, progress=None, cancel=None) -> list:
    """Invent looks for THIS photo: sample lookgen candidates, keep only the
    ones undamaged on the photo, score them on the photo, return the best."""
    probe = _probe(image)
    before = analyze(probe)
    if seed is None:
        seed = int.from_bytes(hashlib.sha1(probe.tobytes()).digest()[:4], "little")
    r = np.random.default_rng(seed)
    taken = {t.lower() for t in taken_names}
    scored = []
    tries = 0
    while len(scored) < max(top, 6) and tries < count * 4:
        if cancel and cancel():
            break
        tries += 1
        s = lookgen.sample(r)
        try:
            after = analyze(lrrender.render(probe, s))
        except Exception:
            continue
        if not _undamaged_on_photo(before, after):
            continue
        k = int(r.integers(0, 1_000_000))
        nm = None
        for j in range(1000):
            kk = k + j
            cand = "%s %s" % (lookgen.ADJ[kk % len(lookgen.ADJ)], lookgen.NOUN[(kk // len(lookgen.ADJ)) % len(lookgen.NOUN)])
            if cand.lower() in taken:
                cand = "%s %s" % (cand, lookgen.SUF[(kk // 900) % len(lookgen.SUF)])
            if cand.lower() not in taken:
                nm = cand
                break
        if nm is None:
            continue
        taken.add(nm.lower())
        st = dict(s)
        st["internalName"] = nm
        st["title"] = nm
        scored.append({"index": -1, "name": nm, "settings": st,
                       "score": round(score_render(before, after), 3),
                       "reasons": reasons(before, after)})
        if progress:
            progress(len(scored), count)
    scored.sort(key=lambda c: -c["score"])
    return scored[:top]
