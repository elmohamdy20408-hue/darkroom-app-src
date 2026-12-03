"""taste.py - learns the photographer's taste from what they accept and how they adjust it (offline, local file).

What is learned is a small measured vector per look: how it moved the photo on four documented axes
(brightness, saturation, warmth, contrast), measured with darkroom.auto_v2.analyze on a probe of the photo.
Two events teach the profile: (1) accepting an Auto look (weight 1), (2) the final result after the user
nudged that look with sliders (weight 2, because the nudge is the stronger statement). The profile is a
weighted running mean with a count, stored as taste.json in the user data folder. It never leaves the machine.

bias(v) is added to lookpick scores once the profile has MIN_N events: positive for looks that move photos the
way the user's accepted looks did, negative for looks that move them the opposite way. It is a nudge of at most
+-W (0.12), not a replacement for the damage guards. A reset deletes the file.
"""
from __future__ import annotations
import json, os, tempfile
import numpy as np

MIN_N = 3
W = 0.12
SCALE = np.array([0.08, 0.08, 0.04, 0.06])
AXES = ("brightness", "saturation", "warmth", "contrast")
CAP = 40.0      # weight cap so old habits fade: the mean keeps moving


def vec(before: dict, after: dict) -> list:
    dl = after["luma_p50"] - before["luma_p50"]
    ds = after["mean_saturation"] - before["mean_saturation"]
    dw = (after["channel_means"][0] - after["channel_means"][2]) - (before["channel_means"][0] - before["channel_means"][2])
    dc = after["luma_std"] - before["luma_std"]
    return [float(dl), float(ds), float(dw), float(dc)]


def _path(d=None):
    if d is None:
        from . import projects
        d = projects.store_dir()
    return os.path.join(str(d), "taste.json")


def load(d=None) -> dict:
    try:
        with open(_path(d), encoding="utf-8") as f:
            p = json.load(f)
        if p.get("format") == "darkroom-taste" and len(p.get("mean", [])) == 4:
            return p
    except (OSError, ValueError):
        pass
    return {"format": "darkroom-taste", "version": 1, "n": 0, "weight": 0.0, "mean": [0.0] * 4, "events": 0}


def save(p: dict, d=None) -> None:
    path = _path(d)
    fd, tmp = tempfile.mkstemp(prefix="taste.", dir=os.path.dirname(path))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(p, f, indent=1)
    os.replace(tmp, path)


def reset(d=None) -> None:
    try:
        os.unlink(_path(d))
    except OSError:
        pass


def learn(p: dict, v: list, weight: float = 1.0) -> dict:
    w0 = min(float(p.get("weight", 0.0)), CAP)
    w1 = w0 + weight
    m = [(p["mean"][i] * w0 + v[i] * weight) / w1 for i in range(4)]
    p = dict(p)
    p.update(mean=m, weight=w1, n=int(p.get("n", 0)) + 1, events=int(p.get("events", 0)) + 1)
    return p


def bias(p: dict | None, v: list) -> float:
    """Score nudge in [-W, +W]; 0 until the profile has MIN_N events."""
    if not p or int(p.get("n", 0)) < MIN_N:
        return 0.0
    d = float(np.linalg.norm((np.array(v) - np.array(p["mean"])) / SCALE))
    return round(W * (1.0 - min(d, 2.0)), 4)


def describe(p: dict) -> str:
    if int(p.get("n", 0)) < MIN_N:
        return "learning (%d of %d events)" % (int(p.get("n", 0)), MIN_N)
    m = p["mean"]
    bits = []
    for name, val, t in zip(AXES, m, (0.015, 0.015, 0.008, 0.012)):
        if abs(val) > t:
            bits.append(("more " if val > 0 else "less ") + name)
    return "you tend to prefer: " + (", ".join(bits) if bits else "neutral looks")
