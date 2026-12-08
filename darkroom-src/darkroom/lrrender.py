"""lrrender.py - render parsed Lightroom preset settings to pixels (round R245).

Takes the parsed settings from lrpreset.parse_preset() and applies the planned
subset to an RGB image. Every transform below is OUR OWN implementation; where
Lightroom's exact math is proprietary or undocumented we implement a documented
approximation and say so. Nothing here claims a measured match to Lightroom
output: render_compared stays 0 until the same-image/same-preset protocol runs
against real Lightroom exports.

IMPLEMENTED_FIELDS lists every crs field that changes pixels in this module.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

IMPLEMENTED_FIELDS = frozenset({
    # basic
    "WhiteBalance", "Temperature", "Tint", "Temp",
    "IncrementalTemperature", "IncrementalTint", "Exposure2012", "Contrast2012",
    "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012",
    "Exposure", "Contrast", "Highlights", "Shadows", "Whites", "Blacks",
    "Brightness", "Recovery", "FillLight", "HighlightRecovery",
    "Texture", "Clarity2012", "Clarity", "Dehaze", "Vibrance", "Saturation",
    "ConvertToGrayscale", "AutoTone",
    # hsl
    *(f"{k}Adjustment{c}" for k in ("Hue", "Saturation", "Luminance")
      for c in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")),
    *(f"GrayMixer{c}" for c in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")),
    # grading / split tone
    "SplitToningShadowHue", "SplitToningShadowSaturation",
    "SplitToningHighlightHue", "SplitToningHighlightSaturation", "SplitToningBalance",
    "ColorGradeMidtoneHue", "ColorGradeMidtoneSat", "ColorGradeMidtoneLum",
    "ColorGradeShadowHue", "ColorGradeShadowSat", "ColorGradeShadowLum",
    "ColorGradeHighlightHue", "ColorGradeHighlightSat", "ColorGradeHighlightLum",
    "ColorGradeGlobalHue", "ColorGradeGlobalSat", "ColorGradeGlobalLum",
    "ColorGradeBlending",
    # tone curve
    "ToneCurveName2012", "ToneCurvePV2012", "ToneCurvePV2012Red",
    "ToneCurvePV2012Green", "ToneCurvePV2012Blue", "ToneCurve", "ToneCurveName",
    "ParametricDarks", "ParametricLights", "ParametricShadows", "ParametricHighlights",
    "ParametricShadowSplit", "ParametricHighlightSplit",
    # detail
    "Sharpness", "SharpenRadius", "SharpenDetail", "SharpenEdgeMasking",
    "LuminanceSmoothing", "ColorNoiseReduction",
    # effects
    "GrainAmount", "GrainSize", "GrainFrequency",
    "PostCropVignetteAmount", "PostCropVignetteMidpoint", "PostCropVignetteFeather",
    "PostCropVignetteStyle", "PostCropVignetteRoundness", "PostCropVignetteHighlightContrast",
    "VignetteFeather", "VignetteRoundness", "ColorGradeBalance", "CurveRefineSaturation",
    "GrainRoughness",
    "VignetteAmount", "VignetteMidpoint",
    # calibration
    "RedHue", "RedSaturation", "GreenHue", "GreenSaturation",
    "BlueHue", "BlueSaturation", "ShadowsTint", "ShadowTint",
    # defringe
    "DefringePurpleAmount", "DefringePurpleHueLo", "DefringePurpleHueHi",
    "DefringeGreenAmount", "DefringeGreenHueLo", "DefringeGreenHueHi",
    # crop
    "CropTop", "CropBottom", "CropLeft", "CropRight", "CropAngle",
    # Batch 2 (own implementation): levels
    "LevelsBlack", "LevelsWhite", "LevelsGamma",
})
# (ColorEngine is a string switch, not a numeric field: it never scales with Amount)

_HUE_CENTERS = {"Red": 0, "Orange": 30, "Yellow": 60, "Green": 120,
                "Aqua": 180, "Blue": 240, "Purple": 275, "Magenta": 315}

# fields the preset-amount slider must NOT scale: geometry, hue picks, ranges, radii
_AMOUNT_NO_SCALE = frozenset({
    "CropTop", "CropBottom", "CropLeft", "CropRight", "CropAngle",
    "SharpenRadius", "SharpenDetail", "SharpenEdgeMasking",
    "GrainSize", "GrainFrequency",
    "PostCropVignetteMidpoint", "PostCropVignetteFeather",
    "VignetteMidpoint", "SplitToningBalance", "ColorGradeBlending",
    "SplitToningShadowHue", "SplitToningHighlightHue",
    "ColorGradeMidtoneHue", "ColorGradeShadowHue",
    "ColorGradeHighlightHue", "ColorGradeGlobalHue",
    "DefringePurpleHueLo", "DefringePurpleHueHi",
    "DefringeGreenHueLo", "DefringeGreenHueHi",
    "ParametricShadowSplit", "ParametricHighlightSplit",
})


def _g(s, name, default=0.0):
    v = s.get(name, default)
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _luma(c):
    return (c * LUMA).sum(-1, keepdims=True)


def _blur(img, radius):
    """Gaussian blur on float arrays of any shape (scipy); PIL fallback for 0..1 color."""
    if radius <= 0.05:
        return img
    try:
        import scipy.ndimage as ndi
        sigma = max(radius / 2.0, 0.3)
        sigmas = (sigma, sigma, 0) if img.ndim == 3 else (sigma, sigma)
        return ndi.gaussian_filter(img.astype(np.float32), sigmas, mode="nearest")
    except ImportError:
        pass
    from PIL import ImageFilter
    a = img
    squeezed = a.ndim == 3 and a.shape[2] == 1
    if squeezed:
        a = a[..., 0]
    mn, mx = float(a.min()), float(a.max())
    if mn < 0 or mx > 1:
        # blur is linear: normalize to 0..1, blur, invert the affine exactly
        rng = max(mx - mn, 1e-6)
        p = Image.fromarray(((a - mn) / rng * 255).astype(np.uint8))
        p = p.filter(ImageFilter.GaussianBlur(radius))
        out = np.asarray(p).astype(np.float32) / 255.0 * rng + mn
    else:
        p = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
        p = p.filter(ImageFilter.GaussianBlur(radius))
        out = np.asarray(p).astype(np.float32) / 255.0
    return out[..., None] if squeezed else out


def _kelvin_to_rgb(k):
    """Approximate blackbody color for a kelvin value (documented approx)."""
    k = np.clip(k, 2000, 12000) / 100.0
    km = np.maximum(k - 60, 1e-3)  # guard fractional powers on the dead branch
    with np.errstate(invalid="ignore"):
        r = np.where(k <= 66, 1.0, np.clip((329.7 * km ** -0.1332) / 255.0, 0, 1))
        g = np.where(k <= 66, np.clip((99.47 * np.log(k) - 161.12) / 255.0, 0, 1),
                     np.clip((288.12 * km ** -0.0755) / 255.0, 0, 1))
        b = np.where(k >= 66, 1.0, np.where(k <= 19, 0.0,
                     np.clip((138.52 * np.log(k - 10) - 305.04) / 255.0, 0, 1)))
    m = np.array([r, g, b], dtype=np.float32)
    return m / max(float(m[1]), 1e-6)  # keep green at 1


COLOR_ENGINE_DEFAULT = "v2"   # r279: linear/OKLab colour tools (darkroom.colorlab); "v1" = old gamma-space maths


def _v2(s):
    return str(s.get("ColorEngine", COLOR_ENGINE_DEFAULT)).lower() != "v1"


def _gate(s, key):
    """Panel enable flags: absent means enabled; present and falsy disables the panel."""
    v = s.get(key)
    if v is None:
        return True
    return v not in (False, 0, "0", "False", "false", "")


def _wb_values(s):
    """Absolute white balance as (kelvin, tint) from the 2012 and legacy keys.

    Lightroom stores the same intent three ways: `Temperature`/`Tint` absolute,
    `IncrementalTemperature`/`IncrementalTint` as offsets on top of the absolute
    (what a preset built from a shot's as-shot WB carries), and the pre-2012
    `Temp` alias. Before this, a preset whose only WB was incremental rendered
    with no shift at all and no warning.
    """
    temp = _g(s, "Temperature", _g(s, "Temp", 6500))
    tint = _g(s, "Tint", 0)
    temp += _g(s, "IncrementalTemperature", 0)
    tint += _g(s, "IncrementalTint", 0)
    return temp, tint


def _white_balance(c, s):
    if s.get("AutoWhiteBalance") in (True, "True", "true", 1):
        # OUR extra: gray-world gains measured on bright pixels (documented approx)
        y = _luma(np.clip(c, 0, 1))[..., 0]
        thr = np.percentile(y, 90)
        bright = c[y >= thr]
        if len(bright) > 50:
            means = bright.mean(0)
            gains = means.mean() / np.maximum(means, 1e-4)
            c = np.clip(c * gains, 0, 1)
        return c
    wb = s.get("WhiteBalance")
    custom = isinstance(wb, str) and wb.lower() == "custom"
    # A preset may carry the numbers without the "Custom" label (Lightroom writes
    # WB="As Shot" or nothing at all); the numbers are the white balance, so the
    # label must not be what decides whether they apply.
    if not (custom or any(k in s for k in ("Temperature", "Tint", "Temp",
                                           "IncrementalTemperature", "IncrementalTint"))):
        return c
    temp, tint = _wb_values(s)
    if temp == 6500 and tint == 0:
        return c
    if _v2(s):
        from . import colorlab
        return colorlab.white_balance_v2(c, temp, tint)
    # corrective gains: neutral at 6500K, higher temp = warmer (LR direction)
    ref = _kelvin_to_rgb(6500)
    m = ref / np.maximum(_kelvin_to_rgb(temp), 1e-3)
    m = m / max(float(m[1]), 1e-6)  # keep green at 1
    out = c * m
    if tint:
        # LR tint: negative = green, positive = magenta (documented approx)
        shift = tint / 150.0 * 0.05
        out[..., 1] = np.clip(out[..., 1] - shift, 0, 1)
        out[..., 0] = np.clip(out[..., 0] + shift * 0.5, 0, 1)
        out[..., 2] = np.clip(out[..., 2] + shift * 0.5, 0, 1)
    return out


def _levels(c, s):
    """Batch 2 levels (our own): black/white input points and a midtone gamma.
    LevelsBlack 0..100 raises the input black point (0..0.45); LevelsWhite 0..100
    lowers the input white point (1..0.55); LevelsGamma -100..100 brightens
    (positive) or darkens midtones (gamma = 2**(v/100)). Zero values: no-op."""
    b, w_, g = _g(s, "LevelsBlack"), _g(s, "LevelsWhite"), _g(s, "LevelsGamma")
    if not (b or w_ or g):
        return c
    lo = b / 100.0 * 0.45
    hi = 1.0 - w_ / 100.0 * 0.45
    x = np.clip((c - lo) / max(hi - lo, 0.05), 0, 1)
    if g:
        x = x ** (1.0 / (2.0 ** (g / 100.0)))
    return x


def _basic_tone(c, s):
    exp = _g(s, "Exposure2012", _g(s, "Exposure", 0))
    if exp:
        c = c * (2.0 ** exp)
    y = _luma(np.clip(c, 0, 1))
    # PV2012 region sliders (documented approximations, our own weights)
    sh = _g(s, "Shadows2012", _g(s, "Shadows", _g(s, "FillLight", 0)))
    hi = _g(s, "Highlights2012", _g(s, "Highlights", -_g(s, "Recovery", 0) - _g(s, "HighlightRecovery", 0)))
    wh = _g(s, "Whites2012", _g(s, "Whites", 0))
    bl = _g(s, "Blacks2012", _g(s, "Blacks", 0))
    if sh:
        c = c + (sh / 100.0) * 0.25 * (1 - np.clip(y * 2, 0, 1))
    if hi:
        c = c + (hi / 100.0) * 0.25 * np.clip(y * 2 - 1, 0, 1)
    if wh:
        c = c + (wh / 100.0) * 0.20 * np.clip(y * 1.5 - 0.5, 0, 1)
    if bl:
        c = c + (bl / 100.0) * 0.20 * np.clip(1 - y * 1.5, 0, 1)
    br = _g(s, "Brightness", 0)
    if br:  # legacy mid-tone shift (approx)
        c = c + (br / 100.0) * 0.30 * (1 - np.abs(y - 0.5) * 2)
    con = _g(s, "Contrast2012", _g(s, "Contrast", 0))
    if con:
        pivot = 0.4356  # mid gray in sRGB gamma (approx of LR's linear pivot)
        k = 1 + (con / 100.0) * 0.6
        c = pivot + (c - pivot) * k
    return c


_NAMED_CURVES = {
    "linear": None,
    "medium contrast": [(0, 0), (64, 54), (128, 128), (192, 202), (255, 255)],
    "strong contrast": [(0, 0), (64, 40), (128, 128), (192, 216), (255, 255)],
}


def _curve_points(pts):
    """Normalize tone-curve point lists: flat numbers, (x,y) pairs, or 'x, y' strings."""
    flat = []
    for item in pts:
        if isinstance(item, str) and "," in item:
            flat.extend(float(p) for p in item.split(",") if p.strip())
        elif isinstance(item, (list, tuple)):
            flat.extend(float(p) for p in item)
        else:
            flat.append(float(item))
    arr = np.array(flat, dtype=np.float32).reshape(-1, 2)
    return arr


def _tone_curve(c, s):
    # parametric regions first (documented approximation)
    pd_, pl, ps, ph = (_g(s, "ParametricDarks"), _g(s, "ParametricLights"),
                       _g(s, "ParametricShadows"), _g(s, "ParametricHighlights"))
    if any((pd_, pl, ps, ph)):
        x = np.clip(c, 0, 1)
        ss = _g(s, "ParametricShadowSplit", 25) / 100.0
        hs = _g(s, "ParametricHighlightSplit", 75) / 100.0
        # Lightroom's four parametric regions: shadows [0, ss], darks [ss, mid],
        # lights [mid, hs], highlights [hs, 1]. The midtone split was ignored, so
        # a preset that moves it landed on the wrong tones.
        # Lightroom's four parametric regions are shadows [0, ss], darks [ss, mid],
        # lights [mid, hs], highlights [hs, 1]. We used to place darks on [0, ss] and
        # lights on [hs, 1], which ignores the midtone split entirely. The correct
        # placement is blended in by how far the mid split is from its 50 default, so
        # a preset at the default renders exactly as before (no shipped look moves)
        # and a preset that moves the split lands on the right tones.
        mid = _g(s, "ParametricMidtoneSplit", 50) / 100.0
        mid = min(max(mid, ss + 0.01), hs - 0.01)
        t = min(1.0, abs(_g(s, "ParametricMidtoneSplit", 50) - 50.0) / 25.0)
        w_dark = np.clip(1 - x / max(ss, 0.05), 0, 1) * (1 - t) + \
            np.clip(1 - np.abs(x - (ss + mid) / 2) / max((mid - ss) / 2, 0.02), 0, 1) * t
        w_light = np.clip((x - hs) / max(1 - hs, 0.05), 0, 1) * (1 - t) + \
            np.clip(1 - np.abs(x - (mid + hs) / 2) / max((hs - mid) / 2, 0.02), 0, 1) * t
        w_shadow = np.clip(1 - np.abs(x - ss / 2) / max(ss, 0.05), 0, 1) * (x < ss)
        w_high = np.clip(1 - np.abs(x - (1 + hs) / 2) / max(1 - hs, 0.05), 0, 1) * (x > hs)
        delta = (ps / 100.0) * w_shadow * 0.20 + (pd_ / 100.0) * w_dark * 0.20 \
              + (ph / 100.0) * w_high * 0.20 + (pl / 100.0) * w_light * 0.20
        c = c + delta
    named = s.get("ToneCurveName2012") or s.get("ToneCurveName")
    pts = s.get("ToneCurvePV2012") or s.get("ToneCurve")
    if pts is None and isinstance(named, str) and named.lower() in _NAMED_CURVES:
        pts = _NAMED_CURVES[named.lower()]
    if pts:
        try:
            arr = _curve_points(pts)
        except (ValueError, TypeError):
            arr = None
        if arr is not None and len(arr) >= 2:
            arr = arr[np.argsort(arr[:, 0])]
            if _v2(s):
                from . import colorlab
                c = colorlab.apply_lut(c, colorlab.pchip_lut(arr))
            else:
                c = (np.interp(np.clip(c, 0, 1) * 255.0, arr[:, 0], arr[:, 1]) / 255.0).astype(np.float32)
    refine = _g(s, "CurveRefineSaturation", 0)
    if refine and "CurveRefineSaturation" in s:
        # The point curve's own saturation refinement: scale chroma, keep lightness.
        from . import colorlab as _cl
        _lab = _cl.srgb_to_oklab(np.clip(c, 0, 1))
        _lab[..., 1:] *= (1 + float(np.clip(refine, -100, 100)) / 100.0 * 0.15)
        c = _cl.lin_to_srgb(_cl.oklab_to_lin(_lab))
    for key in ("ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue"):
        ch = {"ToneCurvePV2012Red": 0, "ToneCurvePV2012Green": 1, "ToneCurvePV2012Blue": 2}[key]
        pts = s.get(key)
        if pts:
            try:
                arr = _curve_points(pts)
            except (ValueError, TypeError):
                arr = None
            if arr is not None and len(arr) >= 2:
                arr = arr[np.argsort(arr[:, 0])]
                if _v2(s):
                    from . import colorlab
                    c[..., ch] = colorlab.apply_lut(c[..., ch], colorlab.pchip_lut(arr))
                else:
                    c[..., ch] = (np.interp(np.clip(c[..., ch], 0, 1) * 255.0, arr[:, 0], arr[:, 1]) / 255.0).astype(np.float32)
    return c


def _hue_weights(h):
    w = {}
    for name, cen in _HUE_CENTERS.items():
        d = np.abs(((h - cen + 180) % 360) - 180)
        w[name] = np.clip(1 - d / 45.0, 0, 1) ** 2
    return w


def _rgb_to_hsv(c):
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx = np.maximum(np.maximum(r, g), b)      # channel views: much faster than c.max(-1) on a packed HxWx3 array
    mn = np.minimum(np.minimum(r, g), b)
    d = mx - mn
    v = mx
    s_ = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0)
    dd = np.maximum(d, 1e-6)
    ok = d > 1e-6
    rc = np.where(ok, (mx - r) / dd, 0)
    gc = np.where(ok, (mx - g) / dd, 0)
    bc = np.where(ok, (mx - b) / dd, 0)
    h = np.where(r == mx, bc - gc, np.where(g == mx, 2.0 + rc - bc, 4.0 + gc - rc))
    h = (h * 60.0) % 360.0
    h = np.where(d <= 1e-6, 0, h)
    return h, s_, v


def _hsv_to_rgb(h, s_, v):
    h = h % 360.0
    i = (h / 60.0).astype(np.int32) % 6
    f = h / 60.0 - np.floor(h / 60.0)
    p = v * (1 - s_)
    q = v * (1 - f * s_)
    t = v * (1 - (1 - f) * s_)
    shp = np.broadcast(h, s_, v).shape
    i = np.broadcast_to(i, shp)
    out = np.empty(shp + (3,), dtype=np.float32)
    # one gather per channel instead of 18 full-frame np.where passes (same values, ~5x faster)
    out[..., 0] = np.choose(i, (v, q, p, p, t, v))
    out[..., 1] = np.choose(i, (t, v, v, q, p, p))
    out[..., 2] = np.choose(i, (p, p, t, v, v, q))
    return out


def _hsl(c, s):
    if s.get("ConvertToGrayscale") in (True, "True", "true", 1, "1"):
        wsum = np.zeros(c.shape[:2], dtype=np.float32)
        mix = np.zeros(c.shape[:2], dtype=np.float32)
        h, s_, _v = _rgb_to_hsv(np.clip(c, 0, 1))
        for name, cen in _HUE_CENTERS.items():
            val = _g(s, f"GrayMixer{name}", 0)
            d = np.abs(((h - cen + 180) % 360) - 180)
            w = np.clip(1 - d / 45.0, 0, 1) ** 2
            wsum += w
            mix += w * (1 + val / 100.0)
        gain = np.where(wsum > 1e-6, mix / np.maximum(wsum, 1e-6), 1.0)
        # r270: hue is undefined (noise) on near-neutral pixels (sky, white dress, grey wall); letting the channel-mixer gain follow that noise gave blotchy flat patches. The mixer now fades in with saturation (none below s=0.04, full from s=0.20).
        gain = 1.0 + (gain - 1.0) * np.clip((s_ - 0.04) / 0.16, 0.0, 1.0)
        gray = _luma(np.clip(c, 0, 1)) * gain[..., None]
        return np.repeat(np.clip(gray, 0, 1), 3, axis=-1)
    active = [f"{k}Adjustment{col}" for k in ("Hue", "Saturation", "Luminance") for col in _HUE_CENTERS
              if _g(s, f"{k}Adjustment{col}", 0) != 0]
    if not active:
        return c
    if _v2(s):
        from . import colorlab
        return colorlab.hsl_v2(c, s, _g)
    h, s_, v = _rgb_to_hsv(np.clip(c, 0, 1))
    dh = np.zeros(h.shape, dtype=np.float32)
    ds = np.zeros(h.shape, dtype=np.float32)
    dl = np.zeros(h.shape, dtype=np.float32)
    for name, cen in _HUE_CENTERS.items():
        ah = _g(s, f"HueAdjustment{name}", 0); asat = _g(s, f"SaturationAdjustment{name}", 0); al = _g(s, f"LuminanceAdjustment{name}", 0)
        if ah == 0 and asat == 0 and al == 0:
            continue                      # that colour band is untouched: skip its full-frame weight pass
        d = np.abs(((h - cen + 180) % 360) - 180)
        w = np.clip(1 - d / 45.0, 0, 1) ** 2
        dh += w * ah
        ds += w * asat / 100.0
        dl += w * al / 100.0
    # r270: same neutral guard for the HSL bands: hue shift and luminance nudge fade out on near-neutral pixels where the hue is noise (saturation change already scales with s)
    _nw = np.clip((s_ - 0.03) / 0.12, 0.0, 1.0)
    dh = dh * _nw; dl = dl * _nw
    h = (h + dh) % 360.0
    s_ = np.clip(s_ * (1 + ds), 0, 1)
    v = np.clip(v + dl * 0.5, 0, 1)  # luminance nudge (approx)
    return _hsv_to_rgb(h, s_, v)


def _hue_rgb(hue):
    return _hsv_to_rgb(np.array(hue, dtype=np.float32), np.array(1.0, dtype=np.float32),
                       np.array(1.0, dtype=np.float32))


def _grade_wheel(c, y, hue, sat, lum, weight, strength=0.4):
    """Blend one grading wheel into c (HxWx3) by luma y and 2D weight (all approx)."""
    if sat == 0 and lum == 0:
        return c
    yl = np.clip(y + lum / 100.0 * 0.5, 0, 1)[..., None]
    target = _hue_rgb(hue)[None, None, :] * yl
    a = np.clip(weight * sat / 100.0 * strength, 0, 1)[..., None]
    out = c * (1 - a) + target * a
    if lum:
        out = np.clip(out + (lum / 100.0) * 0.15 * weight[..., None], 0, 1)
    return out


def _color_grading(c, s):
    if _v2(s):
        from . import colorlab
        return colorlab.grading_v2(c, s, _g)
    y = _luma(np.clip(c, 0, 1))[..., 0]
    blend = _g(s, "ColorGradeBlending", 50) / 100.0
    w_s = np.clip(1 - y * (1.6 + blend), 0, 1)
    w_h = np.clip((y - (0.4 - blend * 0.2)) * (1.6 + blend), 0, 1)
    w_m = np.clip(1 - np.abs(y - 0.5) * (2.2 + blend), 0, 1)
    for wheel, w in (("Shadow", w_s), ("Midtone", w_m), ("Highlight", w_h), ("Global", np.ones_like(y))):
        hue = _g(s, f"ColorGrade{wheel}Hue")
        sat = _g(s, f"ColorGrade{wheel}Sat")
        lum = _g(s, f"ColorGrade{wheel}Lum")
        if hue or sat or lum:
            c = _grade_wheel(c, y, hue, sat, lum, w)
    # legacy split toning (strength tempered after pixel review: 0.5 was visibly
    # over-casting; 0.35 measured acceptable on natural photos, still ours/approx)
    sh_h, sh_s = _g(s, "SplitToningShadowHue"), _g(s, "SplitToningShadowSaturation")
    hi_h, hi_s = _g(s, "SplitToningHighlightHue"), _g(s, "SplitToningHighlightSaturation")
    if sh_s or hi_s:
        bal = _g(s, "SplitToningBalance", 0) / 100.0
        wsh = np.clip(1 - y * (2.0 + bal), 0, 1)
        whi = np.clip(y * (2.0 - bal) - (1 - bal), 0, 1)
        c = _grade_wheel(c, y, sh_h, sh_s, 0, wsh, strength=0.35)
        c = _grade_wheel(c, y, hi_h, hi_s, 0, whi, strength=0.35)
    return c


def _large_blur(y, radius):
    """Large-radius gaussian at reduced resolution (documented perf approximation);
    full-res scipy gaussian at sigma>16 is thousands of taps per pixel."""
    keepdims = y.ndim == 3 and y.shape[2] == 1
    if keepdims:
        y = y[..., 0]
    if radius <= 16:
        out = _blur(y, radius)
        return out[..., None] if keepdims and out.ndim == 2 else out
    k = max(radius / 8.0, 1.0)
    h, w = y.shape[:2]
    small = Image.fromarray((np.clip(y, 0, 1) * 255).astype(np.uint8)).resize(
        (max(int(w / k), 8), max(int(h / k), 8)), Image.BILINEAR)
    sa = np.asarray(small).astype(np.float32) / 255.0
    sa = _blur(sa, radius / k)
    back = Image.fromarray((np.clip(sa, 0, 1) * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)
    out = np.asarray(back).astype(np.float32) / 255.0
    return out[..., None] if keepdims else out


def _local_contrast(c, s):
    if _v2(s):
        from . import colorlab
        tex, cla = _g(s, "Texture"), _g(s, "Clarity2012", _g(s, "Clarity", 0))
        c = colorlab.local_contrast_v2(c, tex, cla, _blur, _large_blur)
        deh = _g(s, "Dehaze")
        return colorlab.dehaze_v2(c, deh, _blur) if deh else c
    y = _luma(np.clip(c, 0, 1))
    tex = _g(s, "Texture")
    if tex:
        r = 1.2
        c = c + (y - _blur(y, r)) * (tex / 100.0) * 0.6
    cla = _g(s, "Clarity2012", _g(s, "Clarity", 0))
    if cla:
        r = max(c.shape[0], c.shape[1]) / 25.0
        c = c + (y - _large_blur(y, r)) * (cla / 100.0) * 0.5
    deh = _g(s, "Dehaze")
    if deh:
        r = max(c.shape[0], c.shape[1]) / 8.0
        fog = _large_blur(y, r)
        # documented approximation: pull toward local contrast, boost saturation slightly
        c = c + (c - fog) * (deh / 100.0) * 0.8
    return c


def _vibrance_sat(c, s):
    vib = _g(s, "Vibrance")
    sat = _g(s, "Saturation")
    if not vib and not sat:
        return c
    if _v2(s):
        from . import colorlab
        return colorlab.vibrance_sat_v2(c, vib, sat)
    h2, sv, v2 = _rgb_to_hsv(np.clip(c, 0, 1))
    gain = np.ones_like(sv)
    if vib:
        gain *= 1 + (vib / 100.0) * (1 - sv)
    if sat:
        gain *= 1 + sat / 100.0
    return _hsv_to_rgb(h2, np.clip(sv * gain, 0, 1), v2)


_TONE_KEYS = ("Exposure2012", "Exposure", "Contrast2012", "Contrast", "Highlights2012",
              "Highlights", "Shadows2012", "Shadows", "Whites2012", "Whites", "Blacks2012",
              "Blacks", "Brightness", "Recovery", "FillLight", "HighlightRecovery",
              "ToneCurvePV2012", "ToneCurve", "ToneCurveName2012", "ToneCurveName",
              "ParametricDarks", "ParametricLights",
              "ParametricShadows", "ParametricHighlights", "AutoTone")


def _has_tone_effect(s):
    """True only when a tone-changing setting is actually active, so neutral
    renders stay bit-identical to the input (rolloff never touches them)."""
    for k in _TONE_KEYS:
        v = s.get(k)
        if k in ("ToneCurveName2012", "ToneCurveName"):
            if isinstance(v, str) and v.lower() not in ("", "linear", "custom"):
                return True
            continue
        if isinstance(v, str) and v in ("True", "true"):
            return True
        if isinstance(v, (list, tuple)) and len(v):
            return True
        try:
            if float(v or 0) != 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


HIGHLIGHT_PROTECT_DEFAULT = False   # r270: the app sets this True; the library default stays native so measurement/fidelity code is unchanged


def _highlight_protect(c, knee=0.80):
    """r270 highlight protection (Darkroom's own, hue-preserving). Where the tone stage pushes the brightest channel above 1.0 (exposure lift on a white dress, strong contrast),
    compress [knee, white] into [knee, 1] with an extended-Reinhard shoulder instead of hard-clipping, scaling R,G,B together so hue and saturation are kept.
    white = 99.9th percentile of the brightest channel (capped at 4). Exact no-op when nothing exceeds 1.0 or for values below the knee."""
    m = np.maximum(np.maximum(c[..., 0], c[..., 1]), c[..., 2])
    ms = m[::4, ::4] if m.ndim == 2 and m.shape[0] > 800 else m   # strided sample: same 99.9th percentile to within noise, 16x cheaper on full-size frames
    top = float(np.percentile(ms, 99.9)) if ms.size else 1.0
    if top <= 1.0005:
        return c
    white = min(top, 4.0)
    R = 1.0 - knee; W = max((white - knee) / R, 1.0001)
    d = np.maximum(m - knee, 0.0) / R
    out = d * (1.0 + d / (W * W)) / (1.0 + d)
    f = np.where(m > knee, knee + R * np.minimum(out, 1.0), m)
    scale = np.where(m > 1e-6, f / np.maximum(m, 1e-6), 1.0).astype(np.float32)
    return c * scale[..., None]


def _soft_highlights(c):
    """OUR highlight rolloff: soft-knee above 0.92 so tone ops compress instead of
    hard-clipping whites (protects bright detail; documented own addition)."""
    return np.where(c > 0.92, 0.92 + 0.08 * np.tanh((c - 0.92) / 0.08), c)


def _sharpen_nr(c, s):
    amt = _g(s, "Sharpness")
    if amt:
        radius = max(_g(s, "SharpenRadius", 1.0), 0.5)
        detail = _g(s, "SharpenDetail", 25) / 100.0
        blurred = _blur(c, radius)
        hp = c - blurred
        masking = _g(s, "SharpenEdgeMasking", 0)
        if masking:
            y = _luma(np.clip(c, 0, 1))
            if min(y.shape[:2]) < 2:
                return c  # gradient undefined on 1px dimension
            gy, gx = np.gradient(y[..., 0])
            edge = np.clip(np.sqrt(gx * gx + gy * gy) * 8, 0, 1)[..., None]
            thr = masking / 100.0
            mask = np.clip((edge - thr * 0.5) / max(1 - thr, 0.1), 0, 1)
            hp = hp * mask
        strength = (amt / 100.0) * (0.6 + 0.9 * detail)
        c = c + hp * strength
    lnr = _g(s, "LuminanceSmoothing")
    if lnr:
        # R246 detail-family: edge-aware luminance NR. LuminanceNoiseReductionDetail
        # (0..100, LR default 50) preserves edges/texture: higher = keep more edge.
        # LuminanceNoiseReductionContrast (0..100, default 0) restores a little
        # micro-contrast after smoothing. Documented approximations, ours.
        detail = _g(s, "LuminanceNoiseReductionDetail", 50.0)
        contrast = _g(s, "LuminanceNoiseReductionContrast", 0.0)
        y = _luma(np.clip(c, 0, 1))
        # NR strength scales the smoothing radius (documented approximation;
        # stronger NR = wider kernel, as in practical denoisers)
        yb = _blur(y, 1.0 + 2.0 * (lnr / 100.0))
        # edge map from the SMOOTHED luma: noise must not read as edge
        gy, gx = np.gradient(yb[..., 0])
        edge = np.clip(np.sqrt(gx * gx + gy * gy) * 8, 0, 1)[..., None]
        preserve = np.clip(edge * (detail / 50.0), 0, 1)
        strength = (lnr / 100.0) * 0.7 * (1.0 - preserve)
        yn = y + (yb - y) * strength
        if contrast:
            yn = yn + (y - yb) * (contrast / 100.0) * 0.15 * preserve
        c = c + (yn - y)
    cnr = _g(s, "ColorNoiseReduction")
    if cnr:
        # ColorNoiseReductionDetail (default 50): edge preservation for chroma.
        # ColorNoiseReductionSmoothness (default 50): scales the chroma blur radius.
        cdetail = _g(s, "ColorNoiseReductionDetail", 50.0)
        csmooth = _g(s, "ColorNoiseReductionSmoothness", 50.0)
        y = _luma(np.clip(c, 0, 1))
        chroma = c - y
        radius = 2.0 * max(csmooth, 1.0) / 50.0
        cb = _blur(chroma, radius)
        yb = _blur(y, 1.0)
        gy, gx = np.gradient(yb[..., 0])
        edge = np.clip(np.sqrt(gx * gx + gy * gy) * 8, 0, 1)[..., None]
        preserve = np.clip(edge * (cdetail / 50.0), 0, 1)
        amt = (cnr / 100.0) * 0.5
        c = y + chroma * (1 - amt * (1.0 - preserve)) + cb * (amt * (1.0 - preserve))
    return c


def _grain(c, s, seed=7):
    amt = _g(s, "GrainAmount")
    if not amt:
        return c
    rng = np.random.default_rng(seed)
    size = max(_g(s, "GrainSize", 25) / 50.0, 0.3)
    freq = _g(s, "GrainFrequency", 50) / 100.0
    n = rng.normal(0, 1, c.shape[:2]).astype(np.float32)
    if size > 0.4:
        n = _blur(n[..., None], size)[..., 0]
    n = n * (amt / 100.0) * 0.09 * (0.5 + 0.5 * freq)
    if "GrainRoughness" in s:
        # Roughness controls how gritty the grain is: boost or damp the high
        # frequencies of the same noise field (documented approximation).
        rough = np.clip(_g(s, "GrainRoughness", 50) / 100.0, 0, 1)
        hp = n - _blur(n[..., None], 1.2)[..., 0]
        n = n + hp * (rough - 0.5) * 1.5
    y = _luma(np.clip(c, 0, 1))[..., 0]
    weight = 1 - np.abs(y - 0.35)  # grain strongest in shadows/mids (approx)
    return c + (n * weight)[..., None]


def _vignette(c, s):
    amt = _g(s, "PostCropVignetteAmount")
    if not amt:
        legacy = _g(s, "VignetteAmount")
        if legacy:
            amt = legacy
        else:
            return c
    h, w = c.shape[:2]
    yy = np.arange(h, dtype=np.float32)[:, None]
    xx = np.arange(w, dtype=np.float32)[None, :]
    cx, cy = w / 2.0, h / 2.0
    dx = (xx - cx) / cx
    dy = (yy - cy) / cy
    d = np.sqrt(dx ** 2 + dy ** 2) / np.sqrt(2)
    # Roundness (Lightroom: -100 square .. 0 default .. +100 circular). The default
    # shape above is the ellipse, so roundness 0 leaves it untouched; positive
    # blends toward a true circle in pixel space, negative toward a rectangle.
    round_ = _g(s, "PostCropVignetteRoundness", _g(s, "VignetteRoundness", 0))
    if round_ > 0:
        k = min(round_ / 100.0, 1.0)
        dc = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / max(min(cx, cy), 1.0)
        d = d * (1 - k) + np.clip(dc, 0, 2) * k
    elif round_ < 0:
        k = min(-round_ / 100.0, 1.0)
        dr = np.maximum(np.abs(dx), np.abs(dy))
        d = d * (1 - k) + dr * k
    mid = _g(s, "PostCropVignetteMidpoint", _g(s, "VignetteMidpoint", 50)) / 100.0
    feather = _g(s, "PostCropVignetteFeather", _g(s, "VignetteFeather", 50)) / 100.0
    start = mid * 0.9
    soft = max(1 - feather, 0.05)
    v = np.clip((d - start) / max((1 - start) * soft + 0.15, 0.05), 0, 1)
    v = v ** 1.5
    # Style: 1 highlight priority (default), 2 colour priority, 3 paint overlay.
    # HighlightContrast protects (or pushes) the bright pixels inside the vignette.
    # Only act when the preset actually asks for a style or a highlight contrast:
    # absent keys keep the shipped look byte-identical.
    style = int(_g(s, "PostCropVignetteStyle", 0)) if "PostCropVignetteStyle" in s else 0
    hc = np.clip(_g(s, "PostCropVignetteHighlightContrast", 0) / 100.0, -1, 1) \
        if "PostCropVignetteHighlightContrast" in s else 0.0
    if style == 1 or hc:
        luma = _luma(np.clip(c, 0, 1))[..., 0]
        hl = np.clip((luma - 0.5) / 0.5, 0, 1)
        if style == 1:
            v = v * (1 - 0.35 * hl)
        if hc:
            v = v * (1 - 0.5 * hc * hl)
    strength = (amt / 100.0) * 0.9
    if style == 3:
        # paint overlay: lay the vignette colour over the frame instead of scaling it
        tint = 0.0 if amt < 0 else 1.0
        a = np.clip(np.abs(strength) * v, 0, 1)[..., None]
        return c * (1 - a) + tint * a
    return c * (1 + strength * v[..., None])


def _calibration(c, s):
    if _v2(s):
        from . import colorlab
        return colorlab.calibration_v2(c, s, _g)
    applied = False
    out = c.copy()
    for ch, base in ((0, "Red"), (1, "Green"), (2, "Blue")):
        hue = _g(s, f"{base}Hue")
        sat = _g(s, f"{base}Saturation")
        if hue:
            # documented approximation: rotate this primary toward its neighbour,
            # energy-conserving; sign picks the next or previous channel
            frac = np.clip(hue / 100.0, -1, 1) * 0.25
            orig = out[..., ch].copy()
            out[..., ch] = orig * (1 - abs(frac))
            nxt = (ch + 1) % 3 if frac >= 0 else (ch - 1) % 3
            out[..., nxt] = np.clip(out[..., nxt] + orig * abs(frac), 0, 1)
            applied = True
        if sat:
            out[..., ch] = np.clip(out[..., ch] * (1 + sat / 100.0 * 0.25), 0, 1)
            applied = True
    tint = _g(s, "ShadowsTint", _g(s, "ShadowTint", 0))
    if tint:
        y = _luma(np.clip(c, 0, 1))
        w = np.clip(1 - y * 2.5, 0, 1)
        shift = tint / 100.0 * 0.06
        out[..., 1] = np.clip(out[..., 1] - shift * w[..., 0], 0, 1)
        out[..., 0] = np.clip(out[..., 0] + shift * 0.5 * w[..., 0], 0, 1)
        out[..., 2] = np.clip(out[..., 2] + shift * 0.5 * w[..., 0], 0, 1)
        applied = True
    return out if applied else c


def _defringe(c, s):
    for color in ("Purple", "Green"):
        amt = _g(s, f"Defringe{color}Amount")
        if not amt:
            continue
        lo = _g(s, f"Defringe{color}HueLo", 30 if color == "Purple" else 40)
        hi = _g(s, f"Defringe{color}HueHi", 70 if color == "Purple" else 60)
        center = {"Purple": 275, "Green": 120}[color]
        h, sv, _v = _rgb_to_hsv(np.clip(c, 0, 1))
        d = np.abs(((h - center + 180) % 360) - 180)
        inrange = (d > lo / 2.0) & (d < hi / 2.0 + 20) & (sv > 0.25)
        y = _luma(np.clip(c, 0, 1))[..., 0]
        if min(y.shape) < 2:
            continue  # gradient undefined on 1px dimension
        gy, gx = np.gradient(y)
        edge = np.sqrt(gx * gx + gy * gy) > 0.12
        mask = (inrange & edge).astype(np.float32) * (amt / 100.0)
        sv2 = sv * (1 - mask)
        h2, _s2, v2 = _rgb_to_hsv(np.clip(c, 0, 1))
        c = _hsv_to_rgb(h2, sv2, v2)
    return c


def _crop(c, s):
    top, bottom = _g(s, "CropTop"), _g(s, "CropBottom", 1)
    left, right = _g(s, "CropLeft"), _g(s, "CropRight", 1)
    angle = _g(s, "CropAngle")
    if not any((top, bottom != 1, left, right != 1, angle)):
        return c
    h, w = c.shape[:2]
    img = Image.fromarray((np.clip(c, 0, 1) * 255).astype(np.uint8))
    x0, y0 = int(left * w), int(top * h)
    x1, y1 = int(right * w), int(bottom * h)
    if x1 > x0 and y1 > y0:
        img = img.crop((x0, y0, x1, y1))
    if angle:
        # LR-style straighten: rotate expanded, then crop the largest inscribed
        # rectangle (no black wedges left in frame)
        import math
        img = img.rotate(-angle, resample=Image.BICUBIC, expand=True)
        w0 = (x1 - x0) if x1 > x0 else w
        h0 = (y1 - y0) if y1 > y0 else h
        th = math.radians(abs(angle))
        sa, ca = abs(math.sin(th)), abs(math.cos(th))
        if sa > 1e-9 and w0 > 0 and h0 > 0:
            sw, sh = (w0, h0) if w0 >= h0 else (h0, w0)
            if sh <= 2 * sa * ca * sw:
                xx_ = 0.5 * sh
                wr, hr = (xx_ / sa, xx_ / ca) if w0 >= h0 else (xx_ / ca, xx_ / sa)
            else:
                cos2 = ca ** 2 - sa ** 2
                wr = (sw * ca - sh * sa) / cos2
                hr = (sh * ca - sw * sa) / cos2
                if w0 < h0:
                    wr, hr = hr, wr
            wr, hr = int(wr * 0.98), int(hr * 0.98)
            cw, chh = img.size
            l = max((cw - wr) // 2, 0); tp = max((chh - hr) // 2, 0)
            img = img.crop((l, tp, l + wr, tp + hr))
    return np.asarray(img).astype(np.float32) / 255.0


def _auto_tone(c, s):
    if s.get("AutoTone") not in (True, "True", "true", 1, "1"):
        return c
    y = _luma(np.clip(c, 0, 1))
    lo, hi = np.percentile(y, 1), np.percentile(y, 99)
    if hi - lo < 0.05:
        return c
    return np.clip((c - lo) / (hi - lo), 0, 1)


def apply_array_local(c: np.ndarray, s: dict) -> np.ndarray:
    """Array-level subset render for local corrections (R246): the stages a
    local adjustment can touch, over a float32 0..1 RGB array. Used by
    localmask.apply_corrections; not a standalone preset render."""
    c = _white_balance(c, s)
    c = _basic_tone(c, s)
    c = _local_contrast(c, s)
    c = _vibrance_sat(c, s)
    c = _sharpen_nr(c, s)
    return c


def render(image: Image.Image, settings: dict, amount: float | None = None,
           owned_creative: bool = False, highlight_protect: bool | None = None) -> Image.Image:
    """Apply parsed preset settings to an RGB PIL image. Returns RGB PIL image.

    owned_creative=False (default): native preset interpretation only, no Darkroom
    additions - highlights that overshoot clip honestly and are reported as such.
    owned_creative=True: our own creative extras (highlight soft-knee rolloff) are
    layered on top; used for Darkroom-authored looks, never silently for native
    preset fidelity measurement."""
    img = image.convert("RGB")
    c = np.asarray(img).astype(np.float32) / 255.0
    s = dict(settings)
    if amount is not None and amount != 100:
        scaled = {}
        for k, v in s.items():
            if isinstance(v, bool) or k in _AMOUNT_NO_SCALE:
                scaled[k] = v  # flags and geometry/range fields never scale
            elif isinstance(v, (int, float)) and k in IMPLEMENTED_FIELDS:
                scaled[k] = v * (amount / 100.0)
            else:
                scaled[k] = v
        s = scaled
    if s.get("lens_on"):
        from . import lenscorr
        c = lenscorr.apply_array(c, s)   # full-frame, before crop and every other edit
    c = _crop(c, s)
    if s.get("CameraProfile") and _v2(s):
        from . import colorlab
        c = colorlab.camera_profile_v2(c, s.get("CameraProfile"))
    c = _white_balance(c, s)
    c = _basic_tone(c, s)
    if HIGHLIGHT_PROTECT_DEFAULT if highlight_protect is None else highlight_protect:
        c = _highlight_protect(c)
    c = _levels(c, s)
    c = _auto_tone(c, s)
    c = _tone_curve(c, s)
    c = _local_contrast(c, s)
    if _gate(s, "EnableColorAdjustments"):
        c = _hsl(c, s)
        c = _vibrance_sat(c, s)
    if _gate(s, "EnableColorAdjustments") and _gate(s, "EnableSplitToning"):
        c = _color_grading(c, s)
    if _gate(s, "EnableCalibration"):
        c = _calibration(c, s)
    c = _defringe(c, s)
    if _gate(s, "EnableDetail"):
        c = _sharpen_nr(c, s)
    if (isinstance(s.get("GradientBasedCorrections"), list)
            or isinstance(s.get("CircularGradientBasedCorrections"), list)):
        from .localmask import apply_corrections  # R246; lazy import, no cycle
        c = apply_corrections(c, s, apply_array_local)
    if _gate(s, "EnableEffects"):
        c = _grain(c, s)
        c = _vignette(c, s)
    if owned_creative and _has_tone_effect(s):
        c = _soft_highlights(c)
    c = np.nan_to_num(c, nan=0.0, posinf=1.0, neginf=0.0)
    if HIGHLIGHT_PROTECT_DEFAULT if highlight_protect is None else highlight_protect:
        c = _highlight_protect(c, knee=0.88)   # r270 second pass: later stages (curves, grading, clarity) can overshoot again; gentler knee, same hue-preserving rule
    out = (np.clip(c, 0, 1) * 255).round().astype(np.uint8)
    return Image.fromarray(out, "RGB")


def render_preset_file(image: Image.Image, path: str) -> Image.Image:
    from .lrpreset import parse_preset
    settings, _raw, _fmt = parse_preset(path)
    return render(image, settings)

_PROFILE_NOTE_KEYS = ("ProfileName", "Look")


def unapplied_profile_notes(settings: dict) -> list[str]:
    """Profile references a preset asked for that this render cannot honour.

    A preset carrying CameraProfile="Embedded" asked for the camera's own
    rendering; without a camera-profile stage it is rendered as sRGB. Until now
    that happened silently, so the look was flattened with no trace of why. One
    line per unhonoured key, naming the value the preset requested.

    Pure: reads a settings dict, touches no pixels and no state, so it is safe to
    call before a render, after a render, or in a batch log.
    """
    s = settings or {}
    notes: list[str] = []
    name = s.get("CameraProfile")
    if name:
        honoured = False
        if _v2(s):
            from .colorlab import PROFILES
            honoured = str(name) in PROFILES
        if not honoured:
            notes.append("CameraProfile '%s' not applied: no camera profile of that name is "
                         "shipped, so this render used sRGB" % str(name))
    for key in _PROFILE_NOTE_KEYS:
        v = s.get(key)
        if v:
            notes.append("%s '%s' not applied: camera and creative profiles are not shipped"
                         % (key, str(v)))
    return notes
