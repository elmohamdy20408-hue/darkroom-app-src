"""Skin-tone readout. Skin = colour range (orange-red hue band) intersected with an optional
person mask (AI select). Reports where skin sits and whether a grade moved it. Linux-tested only."""
from __future__ import annotations
import numpy as np
from PIL import Image
from . import maskops


def skin_mask(rgb: np.ndarray, person: np.ndarray | None = None) -> np.ndarray:
    """rgb float 0..1 HxWx3. Returns float mask 0..1. Hue 5-45 deg, moderate saturation, not dark, not clipped."""
    c = np.clip(rgb, 0, 1).astype(np.float32)
    m = maskops.color_range_mask(c, hue=25.0, hue_range=20.0, sat_min=0.12, sat_max=0.75, soft=10.0)
    v = c.max(-1)
    m = m * np.clip((v - 0.12) / 0.10, 0, 1) * np.clip((0.99 - v) / 0.05, 0, 1)
    if person is not None:
        m = m * np.clip(person.astype(np.float32), 0, 1)
    return m.astype(np.float32)


def readout(img: Image.Image, person: np.ndarray | None = None, max_side: int = 640) -> dict:
    im = img.convert("RGB"); im.thumbnail((max_side, max_side))
    c = np.asarray(im).astype(np.float32) / 255.0
    pm = None
    if person is not None:
        pm = np.asarray(Image.fromarray((np.clip(person, 0, 1) * 255).astype(np.uint8)).resize(im.size)).astype(np.float32) / 255.0
    m = skin_mask(c, pm); w = m.sum()
    cover = float((m > 0.5).mean())
    if w < 50 or cover < 0.002:
        return dict(found=False, coverage=round(cover, 4))
    h, s, v = maskops._hsv(c)
    wn = m / w
    # circular mean hue
    ang = np.deg2rad(h)
    hm = float(np.rad2deg(np.arctan2((np.sin(ang) * wn).sum(), (np.cos(ang) * wn).sum())) % 360)
    return dict(found=True, coverage=round(cover, 4), hue=round(hm, 1), sat=round(float((s * wn).sum()), 3),
                value=round(float((v * wn).sum()), 3),
                hue_ok=bool(5 <= hm <= 45))


def compare(before: Image.Image, after: Image.Image, person=None) -> dict:
    """Skin moved by a grade? Uses the mask from BEFORE on both so the same pixels are compared."""
    a = before.convert("RGB"); b = after.convert("RGB").resize(a.size)
    a.thumbnail((640, 640)); b = b.resize(a.size)
    ca = np.asarray(a).astype(np.float32) / 255; cb = np.asarray(b).astype(np.float32) / 255
    pm = None
    if person is not None:
        pm = np.asarray(Image.fromarray((np.clip(person, 0, 1) * 255).astype(np.uint8)).resize(a.size)).astype(np.float32) / 255
    m = skin_mask(ca, pm); w = m.sum()
    if w < 50:
        return dict(found=False)
    wn = m / w
    ha, sa, va = maskops._hsv(ca); hb, sb, vb = maskops._hsv(cb)
    dh = float(((np.abs((hb - ha + 180) % 360 - 180)) * wn).sum())
    ds = float(((sb - sa) * wn).sum()); dv = float(((vb - va) * wn).sum())
    clip = float(((cb.max(-1) > 0.985) * wn).sum())
    flags = []
    if dh > 8: flags.append("skin hue moved")
    if ds > 0.12: flags.append("skin oversaturated")
    if dv < -0.12: flags.append("skin darkened")
    if clip > 0.03: flags.append("skin highlights clipped")
    return dict(found=True, d_hue=round(dh, 1), d_sat=round(ds, 3), d_value=round(dv, 3), clipped=round(clip, 3), flags=flags, ok=not flags)
