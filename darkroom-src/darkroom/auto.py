"""auto.py - automatic analysis -> suggested adjustments (round R246, v1).

The AUTOMATIC core: analyze a photo, estimate base corrections, and pick the
best-fitting preset from the imported library. Everything is measured on the
actual pixels; the user reviews and can override before export. Nothing here
is labeled "AI"; these are documented statistical estimators.

Own extra setting introduced: AutoWhiteBalance (ours, not a Lightroom field).
"""
from __future__ import annotations

import numpy as np
from PIL import Image

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def analyze(image: Image.Image) -> dict:
    """Measured statistics of an RGB image. All values computed, none assumed."""
    c = np.asarray(image.convert("RGB")).astype(np.float32) / 255.0
    y = (c * LUMA).sum(-1)
    p01, p50, p98 = (float(np.percentile(y, q)) for q in (1, 50, 98))
    means = c.reshape(-1, 3).mean(0)
    bright = c[y > p98 * 0.95]
    cast = (bright.mean(0) - bright.mean()) if len(bright) else np.zeros(3)
    sat = float((c.max(-1) - c.min(-1)).mean())
    return {
        "luma_p01": round(p01, 4), "luma_p50": round(p50, 4), "luma_p98": round(p98, 4),
        "luma_std": round(float(y.std()), 4),
        "channel_means": [round(float(m), 4) for m in means],
        "bright_cast": [round(float(v), 4) for v in cast],
        "mean_saturation": round(sat, 4),
        "shadow_clip_pct": round(float((y < 0.01).mean() * 100), 2),
        "highlight_clip_pct": round(float((y > 0.99).mean() * 100), 2),
    }


def suggest_base(stats: dict) -> tuple[dict, list[str]]:
    """Base correction PROPOSALS from measured stats. Returns (settings, reasons).

    These are suggestions for user review, never auto-applied truths: a global
    cast metric cannot tell a real cast from scene/light-source color (golden
    hour, tungsten, stage light), and percentile exposure heuristics cannot tell
    underexposure from an intentionally low-key frame. Every proposal therefore
    carries a confidence and the pipeline requires user confirmation.
    """
    s: dict = {}
    reasons: list[str] = []
    low_key = stats["luma_p50"] < 0.25
    high_key = stats["luma_p50"] > 0.75
    scene_note = ""
    if low_key:
        scene_note = "frame is dark overall; may be intentionally low-key, confidence LOW"
    elif high_key:
        scene_note = "frame is bright overall; may be intentionally high-key, confidence LOW"
    cast = stats["bright_cast"]
    if max(abs(v) for v in cast) > 0.012:
        s["AutoWhiteBalance"] = True
        reasons.append(f"possible cast in bright tones {cast} (could be scene light, needs review)")
    p98, p01 = stats["luma_p98"], stats["luma_p01"]
    if p98 < 0.85 and p98 > 0.05 and not low_key:
        exp = float(np.clip(np.log2(0.88 / max(p98, 0.05)), -1.5, 1.5))
        if abs(exp) > 0.08:
            s["Exposure2012"] = round(exp, 3)
            reasons.append(f"98th percentile luma {p98} below 0.88 -> suggest exposure {s['Exposure2012']} stops")
    std = stats["luma_std"]
    if std < 0.14:
        con = round(float(np.clip((0.17 - std) * 300, 5, 45)), 1)
        s["Contrast2012"] = con
        reasons.append(f"flat histogram (std {std}) -> contrast +{con}")
    if stats["shadow_clip_pct"] > 2.0:
        s["Shadows2012"] = 25.0
        reasons.append(f"{stats['shadow_clip_pct']}% pixels clipped in shadows -> lift")
    if stats["highlight_clip_pct"] > 2.0:
        s["Highlights2012"] = -30.0
        reasons.append(f"{stats['highlight_clip_pct']}% pixels clipped in highlights -> recover")
    if stats["mean_saturation"] < 0.12:
        s["Vibrance"] = 20.0
        reasons.append(f"low saturation ({stats['mean_saturation']}) -> suggest vibrance +20 (may be an intentional muted look)")
    if scene_note:
        reasons.append(scene_note)
    if not reasons:
        reasons.append("exposure, color and contrast already in range -> no base correction")
    return s, reasons


def score_render(stats_before: dict, stats_after: dict) -> float:
    """Quality heuristic for a candidate render (higher = better). Documented, ours."""
    score = 0.0
    score -= abs(stats_after["luma_p50"] - 0.45) * 2.0            # mid-tones near middle
    score -= abs(stats_after["luma_std"] - 0.17) * 2.0            # healthy contrast
    score -= stats_after["highlight_clip_pct"] * 0.05             # punish clipping
    score -= stats_after["shadow_clip_pct"] * 0.05
    score += min(stats_after["mean_saturation"], 0.35) * 0.5      # reward some color
    score -= abs(stats_after["mean_saturation"] - stats_before["mean_saturation"]) * 0.2
    return round(score, 4)


def auto_adjust(image: Image.Image, preset_paths: list[str] | None = None,
                top: int = 3) -> dict:
    """Full automatic pass: base corrections + ranked preset suggestions.

    Returns dict with measured stats, suggested base settings + reasons, and
    preset candidates ranked by score_render on a downscaled probe render.
    """
    from .lrpreset import parse_preset
    from .lrrender import render

    stats = analyze(image)
    base, reasons = suggest_base(stats)
    probe = image.convert("RGB")
    probe.thumbnail((320, 320))
    base_render = render(probe, base) if base else probe
    base_stats = analyze(base_render)
    candidates = []
    if preset_paths:
        for path in preset_paths:
            try:
                settings, _raw, _fmt = parse_preset(path)
            except Exception:
                continue
            merged = dict(base)
            merged.update(settings)
            r = render(probe, merged)
            sc = score_render(stats, analyze(r))
            candidates.append({"preset": path.split("/")[-1], "score": sc})
        candidates.sort(key=lambda c: -c["score"])
    return {
        "stats": stats,
        "base_settings": base,
        "base_reasons": reasons,
        "requires_user_review": True,
        "confidence": "low" if (stats["luma_p50"] < 0.25 or stats["luma_p50"] > 0.75) else "medium",
        "base_score": score_render(stats, base_stats),
        "preset_candidates": candidates[:top],
    }


def summarize(proposals) -> str:
    """Human-readable review text for (settings, reasons) from suggest_base."""
    settings, reasons = proposals
    if not settings:
        return "Auto review: measured stats look balanced; no base correction proposed."
    lines = ["Auto proposals (review before keeping):"]
    lines += [f"  {k} = {v}" for k, v in settings.items()]
    if reasons:
        lines.append("Why:")
        lines += [f"  - {r}" for r in reasons]
    lines.append("Nothing applied yet; confirm to keep any of these.")
    return "\n".join(lines)
