"""auto_v2.py - automatic analysis -> suggested adjustments (v2, NEW module).

Second generation of the AUTOMATIC core. Like v1 (darkroom/auto.py, unchanged),
everything is a measured statistical estimator with a documented formula; nothing
is labelled "AI" and nothing is auto-applied. Every proposal is for user review.

Public shape is kept from v1 so the GUI can swap v2 in:
    analyze(image) -> dict                      (all v1 keys kept, new keys added)
    suggest_base(stats) -> (settings, reasons)  (per-proposal confidence in reasons)
    score_render(before, after) -> float
    auto_adjust(image, preset_paths=None, top=3) -> dict
    summarize(proposals) -> str

ESTIMATORS (v2 additions over v1) -- formula and "will not suggest when" for each:

1. Whites2012 / Blacks2012 (per-channel percentile headroom)
   Formula: for each channel c, c_hi = percentile(c, 99.5), c_lo = percentile(c, 0.5).
   Headroom above  = 0.92 - max_c(c_hi);  Headroom below = min_c(c_lo) - 0.08.
   Whites = +clip(headroom_above * 160, 0, 60); Blacks = -clip(headroom_below * 160, 0, 60).
   Will NOT suggest when: the frame already uses (nearly) the full range, i.e. any
   channel has percentile(c, 99.9) > 0.995 (Whites) or percentile(c, 0.1) < 0.005
   (Blacks) -- there is then no headroom to open up.

2. Dehaze (dark-channel prior, He et al. 2010 style, measured not "AI")
   Formula: D = min-filter (15x15 minimum_filter) over min(R,G,B);
   haze = percentile(D, 10) (uniform low value) combined with percentile(D, 90)
   being high: hazy = (p90(D) > 0.18) and (p10(D) > 0.12).
   Dehaze = +clip(p90(D) * 180, 5, 60).
   Documented limitation: the dark-channel prior is unreliable on dark scenes
   (a genuinely dark frame has a high dark channel without haze) and on
   uniformly gray/desaturated frames (no chroma to separate veil from scene).
   Will NOT suggest when: luma_p50 < 0.08 (too dark, prior untrustworthy) or
   mean_saturation < 0.08 (gray frame, cannot separate veil from scene).

3. Clarity2012 / Texture (noise-gated)
   Formula: noise estimate N = MAD of the high-pass (luma minus 3x3 mean blur),
   N = median(|hp - median(hp)|) / 0.6745.
   Local-detail energy E = mean(|hp|).
   Clarity = +clip((0.045 - E) * 1200, 0, 40) only when N < 0.008 and E < 0.045.
   Texture = -clip(N * 1200, 5, 25) when N > 0.032 (bounded noise smoothing hint).
   Will NOT suggest positive Clarity/Texture when: N >= 0.008 (noisy frame --
   amplifying texture would amplify noise); negative Texture is only proposed
   when the noise itself is measurable (N > 0.012) and bounded.

4. Skin-tone-aware colour guard
   Formula: skin mask (documented sRGB rule on 0..1 values):
   r > g, r > b, r > 0.37, g > 0.15, b > 0.08, (max-min) > 0.06, (r-g) > 0.06.
   skin_fraction = mean(mask); skin saturation = mean(max-min over mask).
   When skin_fraction > 0.05 the module prefers Vibrance over Saturation and
   caps any positive colour proposal at 15 (was 20-30) so skin does not
   oversaturate. Will NOT suggest Saturation at all when skin is significant.

5. Highlights2012 (per-channel highlight headroom / recovery)
   Formula: clipfrac_c = mean(c > 0.99) per channel; m = max_c clipfrac_c.
   Highlights = -clip(m * 60, 8, 60).
   Will NOT suggest when: m < 0.01 (nothing is actually clipped per channel --
   a luma-only clip is not recovered, per-channel information is required).

6. Per-proposal confidence
   Every reason string ends with "(confidence: high|medium|low)". v1's single
   global confidence is kept as the worst proposal's level for compatibility.
   requires_user_review is always True.

7. score_render v2 = v1 terms plus:
   - noise-amplification penalty: max(0, after.noise_mad - before.noise_mad) * 3
     (a render that raises the measured high-pass MAD destroyed detail into
     noise); and
   - skin-oversaturation penalty: when skin is present, max(0, after.skin_mean_sat
     - before.skin_mean_sat) * 1.5 (a render that pushes skin chroma outward).

KNOWN LIMITS (honest): none of these estimators can know scene intent or artistic
choice. A dark frame may be a deliberate low-key print; a flat histogram may be a
fog shot the user wants flat; a "cast" may be golden hour or stage light; the
dark-channel prior fails on dark or uniformly gray scenes (documented above); the
skin rule is a fixed chroma box and will miss pale/deep skin tones and false-flag
warm objects. Everything is a PROPOSAL with a confidence for user review; nothing
is applied automatically.

No randomness (no RNG at all), no network, no file IO, no GUI imports.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from scipy import ndimage

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

SLIDER_RANGES = {
    "Exposure2012": (-3.0, 3.0), "Contrast2012": (-100.0, 100.0),
    "Highlights2012": (-100.0, 100.0), "Shadows2012": (-100.0, 100.0),
    "Whites2012": (-100.0, 100.0), "Blacks2012": (-100.0, 100.0),
    "Texture": (-100.0, 100.0), "Clarity2012": (-100.0, 100.0),
    "Dehaze": (-100.0, 100.0), "Vibrance": (-100.0, 100.0),
    "Saturation": (-100.0, 100.0),
}


def _clamp_slider(name: str, value: float) -> float:
    lo, hi = SLIDER_RANGES[name]
    return float(np.clip(value, lo, hi))


def _skin_mask(c: np.ndarray) -> np.ndarray:
    """Documented sRGB skin chroma box (0..1 values). Returns boolean mask."""
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx = c.max(-1)
    mn = c.min(-1)
    return (r > g) & (r > b) & (r > 0.37) & (g > 0.15) & (b > 0.08) \
        & ((mx - mn) > 0.06) & ((r - g) > 0.06)


def analyze(image: Image.Image) -> dict:
    """Measured statistics of an RGB image. All v1 keys kept, new keys added."""
    c = np.asarray(image.convert("RGB")).astype(np.float32) / 255.0
    y = (c * LUMA).sum(-1)
    p01, p50, p98 = (float(np.percentile(y, q)) for q in (1, 50, 98))
    p99 = float(np.percentile(y, 99))
    means = c.reshape(-1, 3).mean(0)
    bright = c[y > p98 * 0.95]
    cast = (bright.mean(0) - bright.mean()) if len(bright) else np.zeros(3)
    sat = float((c.max(-1) - c.min(-1)).mean())

    # v2: per-channel percentile headroom for Whites/Blacks.
    chan_hi = [float(np.percentile(c[..., i], 99.5)) for i in range(3)]
    chan_lo = [float(np.percentile(c[..., i], 0.5)) for i in range(3)]
    full_hi = any(float(np.percentile(c[..., i], 99.9)) > 0.995 for i in range(3))
    full_lo = any(float(np.percentile(c[..., i], 0.1)) < 0.005 for i in range(3))

    # v2: dark-channel prior (min filter 15x15 over min(R,G,B)).
    d = ndimage.minimum_filter(c.min(-1), size=15)
    d10 = float(np.percentile(d, 10))
    d90 = float(np.percentile(d, 90))

    # v2: noise via MAD of the high-pass (luma minus 3x3 mean blur).
    blur = ndimage.uniform_filter(y, size=3)
    hp = (y - blur)[1:-1, 1:-1]
    noise_mad = float(np.median(np.abs(hp - np.median(hp))) / 0.6745)
    detail_energy = float(np.abs(hp).mean())

    # v2: skin fraction and skin saturation.
    mask = _skin_mask(c)
    skin_frac = float(mask.mean())
    skin_sat = float((c[mask].max(-1) - c[mask].min(-1)).mean()) if skin_frac > 0.01 else 0.0

    # v2: per-channel highlight clip fractions.
    clip_ch = [float((c[..., i] > 0.99).mean()) for i in range(3)]

    return {
        # ---- v1 keys (unchanged meaning) ----
        "luma_p01": p01, "luma_p50": p50, "luma_p98": p98,
        "luma_p99": p99,
        "luma_std": float(y.std()),
        "channel_means": [float(m) for m in means],
        "bright_cast": [float(v) for v in cast],
        "mean_saturation": sat,
        "shadow_clip_pct": float((y < 0.01).mean() * 100),
        "highlight_clip_pct": float((y > 0.99).mean() * 100),
        # ---- v2 keys ----
        "chan_p995": chan_hi,
        "chan_p05": chan_lo,
        "full_range_high": full_hi,          # some channel reaches ~1.0
        "full_range_low": full_lo,           # some channel reaches ~0.0
        "dark_channel_p10": d10,
        "dark_channel_p90": d90,
        "noise_mad": noise_mad,
        "detail_energy": detail_energy,
        "skin_fraction": skin_frac,
        "skin_mean_sat": skin_sat,
        "clip_pct_per_channel": [v * 100 for v in clip_ch],
    }


def suggest_base(stats: dict) -> tuple[dict, list[str]]:
    """Base correction PROPOSALS from measured stats. Returns (settings, reasons).

    Each reason ends with "(confidence: high|medium|low)" for that proposal.
    These are suggestions for user review, never auto-applied: none of the
    estimators can read scene intent (see KNOWN LIMITS in the module docstring).
    """
    s: dict = {}
    reasons: list[str] = []

    def add(key: str, value: float, why: str, conf: str) -> None:
        s[key] = _clamp_slider(key, value)
        reasons.append(f"{key}: {why} (confidence: {conf})")

    p01, p50, p98, p99 = stats["luma_p01"], stats["luma_p50"], stats["luma_p98"], stats["luma_p99"]
    std = stats["luma_std"]
    noise = stats["noise_mad"]
    sat = stats["mean_saturation"]
    skin = stats["skin_fraction"]

    # --- AutoWhiteBalance (own setting, kept from v1 with a saturation guard) ---
    # The bright-tone cast metric cannot tell a cast from strongly coloured
    # scene light, so it is skipped on highly saturated frames (sat > 0.2),
    # where a "cast" is far more likely to be the subject's own colour.
    cast = stats["bright_cast"]
    if max(abs(v) for v in cast) > 0.012 and sat <= 0.2:
        s["AutoWhiteBalance"] = True
        reasons.append(f"AutoWhiteBalance: possible cast in bright tones {cast}; "
                       f"could be scene light (confidence: low)")

    # --- Exposure (intentional low-key/high-key detection) ---
    # Underexposed = uniformly dark: 99th percentile luma well below target.
    # Low-key INTENTIONAL frames still reach near-white somewhere (p99 >= 0.85,
    # e.g. a small bright highlight) -> never touched.
    if p99 < 0.85 and p99 > 0.05:
        exp = float(np.clip(np.log2(0.88 / max(p99, 0.05)), -3.0, 3.0))
        if exp > 0.1:  # only positive; negative exposure handled below
            conf = "medium" if p50 >= 0.25 else "low"
            add("Exposure2012", exp,
                f"99th percentile luma {p99} below 0.88 with unused headroom", conf)
    # Overexposed = bright mid-tones AND no true blacks anywhere (p01 high).
    if p01 > 0.25:
        exp = float(np.clip(np.log2(0.45 / max(p50, 0.05)), -3.0, 0.0))
        if exp < -0.1:
            add("Exposure2012", exp,
                f"darkest 1% of luma is {p01}: no true blacks, frame pulled down", "medium")

    # --- Contrast (v1 logic, gated by noise: noise inflates std) ---
    if std < 0.14 and noise < 0.012:
        con = float(np.clip((0.17 - std) * 300, 5, 45))
        add("Contrast2012", con, f"flat histogram (luma std {std})", "medium")

    # --- Shadows (v1 logic) ---
    if stats["shadow_clip_pct"] > 2.0:
        add("Shadows2012", 25.0, f"{stats['shadow_clip_pct']}% luma pixels at black", "medium")

    # --- Highlights (v2 req 5: per-channel headroom, recover only what is clipped) ---
    m = max(stats["clip_pct_per_channel"]) / 100.0
    if m >= 0.02:  # below 2% per channel, the "clip" is just a natural gradient top
        strength = float(np.clip(m * 60, 8, 60))
        add("Highlights2012", -strength,
            f"per-channel clip up to {m * 100:.1f}% (only the clipped range is pulled)", "high")

    # --- Whites / Blacks (v2 req 1: per-channel percentile headroom) ---
    if not stats["full_range_high"]:
        headroom = 0.92 - max(stats["chan_p995"])
        if headroom > 0.04:
            conf = "high" if p01 < 0.10 else "low"
            add("Whites2012", float(np.clip(headroom * 160, 0, 60)),
                f"per-channel 99.5th percentile peaks at {max(stats['chan_p995'])}: unused top headroom", conf)
    if not stats["full_range_low"]:
        headroom = min(stats["chan_p05"]) - 0.08
        if headroom > 0.04:
            conf = "high" if p98 > 0.7 else "low"
            add("Blacks2012", -float(np.clip(headroom * 160, 0, 60)),
                f"per-channel 0.5th percentile bottoms at {min(stats['chan_p05'])}: unused shadow floor", conf)

    # --- Dehaze (v2 req 2: dark-channel prior with dark/gray-scene guard) ---
    if stats["dark_channel_p90"] > 0.18 and stats["dark_channel_p10"] > 0.12 \
            and p50 >= 0.08 and sat >= 0.08:
        hz = float(np.clip(stats["dark_channel_p90"] * 180, 5, 60))
        conf = "medium" if p50 >= 0.25 else "low"  # prior unreliable on dark scenes
        add("Dehaze", hz,
            f"dark-channel prior {stats['dark_channel_p10']}..{stats['dark_channel_p90']} suggests veiling glare", conf)

    # --- Clarity / Texture (v2 req 3: noise-gated) ---
    if noise < 0.008 and stats["detail_energy"] < 0.045:
        cla = float(np.clip((0.045 - stats["detail_energy"]) * 1200, 0, 40))
        if cla >= 5:
            add("Clarity2012", cla, f"low local detail energy {stats['detail_energy']} on a clean frame (noise {noise})", "medium")
    elif noise > 0.032:
        add("Texture", -float(np.clip(noise * 1200, 5, 25)),
            f"measured noise MAD {noise}: bounded negative Texture to smooth instead of sharpening", "medium")

    # --- Colour (v2 req 4: skin-tone-aware guard) ---
    if skin > 0.05:
        if sat < 0.12:
            add("Vibrance", 15.0,
                f"low saturation ({sat}) with {skin * 100:.0f}% skin pixels: vibrance only, capped at 15 to protect skin", "medium")
        # Never Saturation when skin is significant.
    else:
        if sat < 0.12:
            add("Vibrance", 20.0, f"low saturation ({sat}); may be an intentional muted look", "low")
        elif sat > 0.45:
            add("Saturation", -10.0, f"very high saturation ({sat}); may be intentional", "low")

    if not reasons:
        reasons.append("exposure, color and contrast already in range -> no base correction (confidence: high)")
    return s, reasons


def score_render(stats_before: dict, stats_after: dict) -> float:
    """Quality heuristic for a candidate render (higher = better). Documented, ours.

    v1 terms kept, plus two documented v2 penalties:
    - noise amplification: max(0, after.noise_mad - before.noise_mad) * 3
    - skin oversaturation: when skin is present in both, max(0, after.skin_mean_sat
      - before.skin_mean_sat) * 1.5
    """
    score = 0.0
    score -= abs(stats_after["luma_p50"] - 0.45) * 2.0            # mid-tones near middle
    score -= abs(stats_after["luma_std"] - 0.17) * 2.0            # healthy contrast
    score -= stats_after["highlight_clip_pct"] * 0.05             # punish clipping
    score -= stats_after["shadow_clip_pct"] * 0.05
    score += min(stats_after["mean_saturation"], 0.35) * 0.5      # reward some color
    score -= abs(stats_after["mean_saturation"] - stats_before["mean_saturation"]) * 0.2
    # v2: a render that raises the measured high-pass MAD turned detail into noise.
    score -= max(0.0, stats_after["noise_mad"] - stats_before["noise_mad"]) * 3.0
    # v2: a render that pushes skin chroma outward oversaturates people.
    if stats_before.get("skin_fraction", 0) > 0.05 and stats_after.get("skin_fraction", 0) > 0.05:
        score -= max(0.0, stats_after["skin_mean_sat"] - stats_before["skin_mean_sat"]) * 1.5
    return float(score)


def _proposal_confidence(reasons: list[str]) -> dict:
    """Parse per-proposal confidence levels out of the reason strings."""
    conf: dict = {}
    for r in reasons:
        if "(confidence: " in r and ":" in r:
            key = r.split(":", 1)[0].strip()
            level = r.rsplit("(confidence: ", 1)[1].rstrip(")").strip()
            conf[key] = level
    return conf


def auto_adjust(image: Image.Image, preset_paths: list[str] | None = None,
                top: int = 3) -> dict:
    """Full automatic pass: base corrections + ranked preset suggestions.

    Returns dict with measured stats, suggested base settings + reasons (with
    per-proposal confidence), and preset candidates ranked by score_render on a
    downscaled probe render. Nothing is applied; requires_user_review is always
    True. Same shape as v1 plus the "proposal_confidence" and "render_backend"
    keys ("lrrender" when the real render path is available, "standalone"
    fallback otherwise).
    """
    try:
        from .lrpreset import parse_preset
        from .lrrender import render
        have_render = True
        backend = "lrrender"
    except ImportError:  # standalone use (tests/GUI-free import): preset ranking unavailable
        have_render = False
        backend = "standalone"

    stats = analyze(image)
    base, reasons = suggest_base(stats)
    probe = image.convert("RGB")
    probe.thumbnail((320, 320))
    if have_render:
        base_render = render(probe, base) if base else probe
    else:
        base_render = probe
    base_stats = analyze(base_render)
    candidates = []
    if have_render and preset_paths:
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
    conf = _proposal_confidence(reasons)
    global_conf = min(conf.values(), key=["high", "medium", "low"].index) if conf else "medium"
    return {
        "stats": stats,
        "base_settings": base,
        "base_reasons": reasons,
        "requires_user_review": True,          # always, by contract
        "confidence": global_conf,             # v1 compatibility: worst proposal
        "proposal_confidence": conf,           # v2: per-proposal
        "base_score": score_render(stats, base_stats),
        "render_backend": backend,   # "lrrender" = real render path; "standalone" = fallback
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
