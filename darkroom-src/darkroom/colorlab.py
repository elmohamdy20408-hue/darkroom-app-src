"""darkroom.colorlab - colour engine v2 (OUR OWN code, numpy only).

Steps A-F of the colour plan: float32 linear-light / OKLab maths for the colour tools,
smooth monotone curves, perceptual HSL, colour grading wheels, Bradford white balance,
matrix calibration, vibrance with skin guard, dark-channel dehaze, lightness-only clarity.

Everything is an approximation of the Lightroom-style controls by intent. No Lightroom
parity is claimed; behaviour is measured by tests, not asserted.
"""
from __future__ import annotations

import numpy as np

F32 = np.float32

# ---------------------------------------------------------------- colour spaces
_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]], dtype=F32)
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]], dtype=F32)
_M1I = np.linalg.inv(_M1).astype(F32)
_M2I = np.linalg.inv(_M2).astype(F32)

_RGB2XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                     [0.2126729, 0.7151522, 0.0721750],
                     [0.0193339, 0.1191920, 0.9503041]], dtype=np.float64)
_XYZ2RGB = np.linalg.inv(_RGB2XYZ)
_BRAD = np.array([[0.8951, 0.2664, -0.1614],
                  [-0.7502, 1.7135, 0.0367],
                  [0.0389, -0.0685, 1.0296]], dtype=np.float64)


def srgb_to_lin(c):
    c = np.asarray(c, dtype=F32)
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0) + 0.055) / 1.055) ** 2.4).astype(F32)


def lin_to_srgb(c):
    c = np.asarray(c, dtype=F32)
    cc = np.maximum(c, 0)
    return np.where(cc <= 0.0031308, cc * 12.92, 1.055 * cc ** (1 / 2.4) - 0.055).astype(F32)


def lin_to_oklab(lin):
    lms = lin @ _M1.T
    return (np.cbrt(lms) @ _M2.T).astype(F32)


def oklab_to_lin(lab):
    lms = lab @ _M2I.T
    return ((lms * lms * lms) @ _M1I.T).astype(F32)


def srgb_to_oklab(c):
    return lin_to_oklab(srgb_to_lin(c))


def _lab_to_lch(lab):
    a, b = lab[..., 1], lab[..., 2]
    return lab[..., 0], np.hypot(a, b), (np.degrees(np.arctan2(b, a)) % 360.0)


def _lch_to_lab(L, C, h):
    r = np.radians(h)
    return np.stack([L, C * np.cos(r), C * np.sin(r)], axis=-1).astype(F32)


def _lab_to_srgb_gamut(lab):
    """OKLab -> sRGB 0..1. Out-of-gamut pixels lose chroma (lightness and hue kept) instead of hard clipping."""
    lin = oklab_to_lin(lab)
    bad = (lin.min(-1) < 0) | (lin.max(-1) > 1)
    if bad.any():
        sub = lab[bad]
        lo = np.zeros(len(sub), dtype=F32)
        hi = np.ones(len(sub), dtype=F32)
        for _ in range(7):
            mid = (lo + hi) / 2
            t = sub.copy()
            t[:, 1] *= mid
            t[:, 2] *= mid
            l2 = oklab_to_lin(t)
            ok = (l2.min(-1) >= -1e-4) & (l2.max(-1) <= 1 + 1e-4)
            lo = np.where(ok, mid, lo)
            hi = np.where(ok, hi, mid)
        sub[:, 1] *= lo
        sub[:, 2] *= lo
        lin[bad] = oklab_to_lin(sub)
    return lin_to_srgb(np.clip(lin, 0, 1))


def _smooth(x, e0, e1):
    t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0, 1)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- curves (step C)
def pchip_lut(points, n=1024):
    """Monotone cubic (Fritsch-Carlson) curve through points on a 0..255 grid -> LUT of n entries (0..1)."""
    p = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    p = p[np.argsort(p[:, 0])]
    keep = np.concatenate([[True], np.diff(p[:, 0]) > 1e-9])
    p = p[keep]
    x, y = p[:, 0] / 255.0, p[:, 1] / 255.0
    xs = np.linspace(0, 1, n)
    if len(x) < 2:
        return xs.astype(F32)
    h = np.diff(x)
    d = np.diff(y) / h
    m = np.zeros(len(x))
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(x) - 1):
        if d[i - 1] * d[i] <= 0:
            m[i] = 0.0
        else:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    for i in range(len(d)):                      # keep monotone
        if abs(d[i]) < 1e-12:
            m[i] = m[i + 1] = 0.0
        else:
            a, b = m[i] / d[i], m[i + 1] / d[i]
            s = a * a + b * b
            if s > 9:
                t = 3 / np.sqrt(s)
                m[i], m[i + 1] = t * a * d[i], t * b * d[i]
    idx = np.clip(np.searchsorted(x, xs, side="right") - 1, 0, len(x) - 2)
    t = (xs - x[idx]) / h[idx]
    t2, t3 = t * t, t * t * t
    out = (2 * t3 - 3 * t2 + 1) * y[idx] + (t3 - 2 * t2 + t) * h[idx] * m[idx] \
        + (-2 * t3 + 3 * t2) * y[idx + 1] + (t3 - t2) * h[idx] * m[idx + 1]
    # extend flat outside the point range
    out = np.where(xs < x[0], y[0], np.where(xs > x[-1], y[-1], out))
    return np.clip(out, 0, 1).astype(F32)


def apply_lut(ch, lut):
    xs = np.linspace(0, 1, len(lut), dtype=F32)
    return np.interp(np.clip(ch, 0, 1), xs, lut).astype(F32)


# ---------------------------------------------------------------- HSL (step B)
# band centres in OKLCh hue degrees (measured from sRGB primaries/secondaries, see tests)
BAND_ORDER = ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")
BAND_HUE = {"Red": 29.0, "Orange": 58.0, "Yellow": 104.0, "Green": 143.0,
            "Aqua": 195.0, "Blue": 264.0, "Purple": 300.0, "Magenta": 335.0}


def band_weights(h):
    """Partition-of-unity raised-cosine weights over the 8 band centres (circular)."""
    cen = np.array([BAND_HUE[n] for n in BAND_ORDER], dtype=F32)
    k = len(cen)
    d = (h[..., None] - cen) % 360.0          # distance going up from each centre
    # next centre distance
    nxt = (np.roll(cen, -1) - cen) % 360.0
    w = np.zeros(h.shape + (k,), dtype=F32)
    t = d / nxt                               # 0..1 means h lies between centre i and i+1
    inside = t < 1.0
    ww = 0.5 + 0.5 * np.cos(np.pi * np.clip(t, 0, 1))   # 1 at centre i -> 0 at centre i+1
    w += np.where(inside, ww, 0)
    nxt_w = np.where(inside, 1 - ww, 0)
    w += np.roll(nxt_w, 1, axis=-1)
    return w


def hsl_v2(c, s, g):
    """c: sRGB 0..1 (H,W,3). s: settings dict; g(s, key, default) reads numbers."""
    act = []
    for n in BAND_ORDER:
        ah, asat, al = g(s, f"HueAdjustment{n}", 0), g(s, f"SaturationAdjustment{n}", 0), g(s, f"LuminanceAdjustment{n}", 0)
        act.append((ah, asat, al))
    if not any(a or b or d for a, b, d in act):
        return c
    lab = srgb_to_oklab(np.clip(c, 0, 1))
    L, C, h = _lab_to_lch(lab)
    ah = np.array([a[0] for a in act], dtype=F32)
    asat = np.array([a[1] for a in act], dtype=F32)
    al = np.array([a[2] for a in act], dtype=F32)
    grid = np.linspace(0, 360, 1441, dtype=F32)        # per-hue lookup: weights are a smooth function of hue only
    wg = band_weights(grid % 360.0)
    lut = np.stack([(wg * ah).sum(-1), (wg * asat).sum(-1), (wg * al).sum(-1)], -1)
    hq = h * 4.0
    i0 = np.clip(hq.astype(np.int32), 0, 1439)
    fr = (hq - i0)[..., None]
    v = lut[i0] * (1 - fr) + lut[i0 + 1] * fr
    nw = _smooth(C, 0.012, 0.05)                      # hue is noise on near-neutral pixels
    dh = v[..., 0] / 100.0 * 30.0 * nw                 # +-30 degrees at +-100
    ds = v[..., 1] / 100.0
    dl = v[..., 2] / 100.0 * nw
    C2 = np.maximum(C * np.where(ds >= 0, 1 + ds, 1 + ds), 0)
    # sat boost is damped for already vivid pixels so it does not slam into the gamut edge
    C2 = np.where(ds > 0, C + (C2 - C) * (1 - 0.5 * _smooth(C, 0.15, 0.3)), C2)
    L2 = np.clip(L + dl * 0.22 * (1 - 0.5 * L), 0, 1.2)
    return _lab_to_srgb_gamut(_lch_to_lab(L2, C2, (h + dh) % 360.0))


# ---------------------------------------------------------------- vibrance / saturation (step E)
def vibrance_sat_v2(c, vib, sat):
    if not vib and not sat:
        return c
    lab = srgb_to_oklab(np.clip(c, 0, 1))
    L, C, h = _lab_to_lch(lab)
    gain = np.ones_like(C)
    if vib:
        low = 1 - _smooth(C, 0.02, 0.28)               # muted colours get more
        skin = np.exp(-0.5 * ((((h - 50 + 180) % 360) - 180) / 22.0) ** 2)  # orange/skin hues
        guard = 1 - 0.55 * skin * (vib > 0)
        gain = gain * (1 + (vib / 100.0) * low * guard * 0.9)
    if sat:
        gain = gain * (1 + sat / 100.0)
    C2 = np.maximum(C * gain, 0)
    return _lab_to_srgb_gamut(_lch_to_lab(L, C2, h))


# ---------------------------------------------------------------- colour grading (step D)
def _hue_to_oklab_dir(hue_deg):
    """LR-style HSV hue (0..360) -> OKLCh hue angle of that pure sRGB colour."""
    import colorsys
    r, g, b = colorsys.hsv_to_rgb((hue_deg % 360.0) / 360.0, 1.0, 1.0)
    lab = srgb_to_oklab(np.array([[[r, g, b]]], dtype=F32))
    return float(np.degrees(np.arctan2(lab[0, 0, 2], lab[0, 0, 1])) % 360.0)


def grading_v2(c, s, g):
    wheels = {}
    for name in ("Shadow", "Midtone", "Highlight", "Global"):
        hue, sat, lum = g(s, f"ColorGrade{name}Hue", 0), g(s, f"ColorGrade{name}Sat", 0), g(s, f"ColorGrade{name}Lum", 0)
        if sat or lum:
            wheels[name] = (hue, sat, lum)
    # legacy split toning folds into the shadow / highlight wheels
    sh_s, hi_s = g(s, "SplitToningShadowSaturation", 0), g(s, "SplitToningHighlightSaturation", 0)
    if sh_s and "Shadow" not in wheels:
        wheels["Shadow"] = (g(s, "SplitToningShadowHue", 0), sh_s * 0.7, 0)
    if hi_s and "Highlight" not in wheels:
        wheels["Highlight"] = (g(s, "SplitToningHighlightHue", 0), hi_s * 0.7, 0)
    if not wheels:
        return c
    blend = g(s, "ColorGradeBlending", 50) / 100.0
    bal = g(s, "SplitToningBalance", 0) / 100.0
    if "ColorGradeBalance" in s:
        # 2012 colour-grading balance; it moves the same split the legacy key does,
        # and before this it was dropped on the floor.
        bal = g(s, "ColorGradeBalance", 0) / 100.0
    lab = srgb_to_oklab(np.clip(c, 0, 1))
    L = lab[..., 0]
    pivot = 0.62 - 0.25 * bal                          # balance moves the shadow/highlight split
    width = 0.12 + 0.30 * blend                        # blending widens the overlap
    w_sh = 1 - _smooth(L, pivot - width - 0.1, pivot + width - 0.1)
    w_hi = _smooth(L, pivot - width + 0.1, pivot + width + 0.1)
    w_mid = np.clip(1 - w_sh - w_hi, 0, 1)
    ws = {"Shadow": w_sh, "Highlight": w_hi, "Midtone": w_mid, "Global": np.ones_like(L)}
    out = lab.copy()
    for name, (hue, sat, lum) in wheels.items():
        ang = np.radians(_hue_to_oklab_dir(hue))
        amt = ws[name] * (sat / 100.0) * 0.075         # chroma offset in OKLab units, lightness untouched
        out[..., 1] += amt * np.cos(ang)
        out[..., 2] += amt * np.sin(ang)
        if lum:
            out[..., 0] += ws[name] * (lum / 100.0) * 0.12
    return _lab_to_srgb_gamut(out)


# ---------------------------------------------------------------- white balance (step E)
def _planck_uv(T):
    T = float(np.clip(T, 1500, 20000))
    u = (0.860117757 + 1.54118254e-4 * T + 1.28641212e-7 * T * T) / (1 + 8.42420235e-4 * T + 7.08145163e-7 * T * T)
    v = (0.317398726 + 4.22806245e-5 * T + 4.20481691e-8 * T * T) / (1 + 2.89741816e-5 * T + 1.61456053e-7 * T * T)
    return u, v


def _uv_to_XYZ(u, v):
    d = 2 * u - 8 * v + 4
    x, y = 3 * u / d, 2 * v / d
    return np.array([x / y, 1.0, (1 - x - y) / y])


def wb_matrix(temp, tint, ref_temp=6500.0):
    """Linear-RGB 3x3: Bradford adaptation from a scene white at (temp, tint) to the 6500 K white.
    Positive tint = scene white greener = result more magenta (same direction as LR); identity at (6500, 0)."""
    u, v = _planck_uv(temp)
    v = v + tint / 150.0 * 0.02
    src = _uv_to_XYZ(u, v)
    dst = _uv_to_XYZ(*_planck_uv(ref_temp))
    ls, ld = _BRAD @ src, _BRAD @ dst
    adapt = np.linalg.inv(_BRAD) @ np.diag(ld / ls) @ _BRAD
    m = _XYZ2RGB @ adapt @ _RGB2XYZ
    m = m / (m @ np.ones(3))[1]                        # green of white stays 1 (exposure kept)
    return m.astype(F32)


def white_balance_v2(c, temp, tint):
    m = wb_matrix(temp, tint)
    lin = srgb_to_lin(np.clip(c, 0, 4))
    return lin_to_srgb(np.clip(lin @ m.T, 0, None))


# ---------------------------------------------------------------- calibration (step E)
def calibration_v2(c, s, g):
    M = np.eye(3, dtype=np.float64)
    used = False
    for ch, base in ((0, "Red"), (1, "Green"), (2, "Blue")):
        hue, sat = g(s, f"{base}Hue", 0), g(s, f"{base}Saturation", 0)
        col = np.zeros(3)
        col[ch] = 1.0
        if hue:
            f = float(np.clip(hue / 100.0, -1, 1)) * 0.3
            nxt = (ch + 1) % 3 if f >= 0 else (ch - 1) % 3
            col[ch] = 1 - abs(f)
            col[nxt] = abs(f)
            used = True
        if sat:
            grey = np.full(3, col.sum() / 3.0)
            col = grey + (col - grey) * (1 + float(np.clip(sat / 100.0, -1, 1)) * 0.6)
            used = True
        M[:, ch] = col
    tint = g(s, "ShadowsTint", g(s, "ShadowTint", 0))
    if not used and not tint:
        return c
    out = np.clip(c, 0, 1)
    if used:
        M = M / M.sum(1, keepdims=True)
        lin = srgb_to_lin(out)
        out = lin_to_srgb(np.clip(lin @ M.T.astype(F32), 0, None))
    if tint:
        lab = srgb_to_oklab(np.clip(out, 0, 1))
        w = 1 - _smooth(lab[..., 0], 0.15, 0.55)
        lab[..., 1] += tint / 100.0 * 0.035 * w        # +a = magenta side, -a = green side
        out = _lab_to_srgb_gamut(lab)
    return out


# ---------------------------------------------------------------- dehaze (step F)
def _min_filter_small(img, r):
    from PIL import Image, ImageFilter
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    im = im.filter(ImageFilter.MinFilter(2 * r + 1))
    return np.asarray(im).astype(F32) / 255.0


def dehaze_v2(c, amount, blur_fn):
    """amount -100..100. Positive: dark-channel haze removal (transmission estimate, airlight from the
    haziest pixels). Negative: adds haze. Works in linear light."""
    if not amount:
        return c
    from PIL import Image
    lin = srgb_to_lin(np.clip(c, 0, 1))
    h, w = lin.shape[:2]
    k = max(1, int(max(h, w) / 480))
    sm = lin[::k, ::k]
    dark = sm.min(-1)
    dark = _min_filter_small(np.clip(lin_to_srgb(dark), 0, 1), 7)   # patch minimum on a 480px copy
    dark_lin = srgb_to_lin(dark)
    n = max(int(dark.size * 0.002), 1)
    idx = np.argpartition(dark_lin.ravel(), -n)[-n:]
    A = np.clip(sm.reshape(-1, 3)[idx].mean(0), 0.2, 0.98)
    if amount > 0:
        wgt = 0.9 * min(amount, 100) / 100.0
        t = 1 - wgt * (dark_lin / max(float(A.mean()), 1e-3))
        t = np.clip(t, 0.2, 1.0)
        t_full = np.asarray(Image.fromarray(t).resize((w, h), Image.BILINEAR)).astype(F32)
        t_full = blur_fn(t_full, max(h, w) / 120.0)
        J = (lin - A) / t_full[..., None] + A
        out = np.clip(J, 0, None)
    else:
        a = min(-amount, 100) / 100.0 * 0.35
        out = lin * (1 - a) + A * a
    return lin_to_srgb(out)


# ---------------------------------------------------------------- clarity / texture on lightness (step F)
def local_contrast_v2(c, texture, clarity, blur_small, blur_large):
    if not texture and not clarity:
        return c
    lab = srgb_to_oklab(np.clip(c, 0, 1))
    L = lab[..., 0]
    c0 = lab[..., 1:3].copy()
    h, w = L.shape
    if texture:
        d = L - blur_small(L, 1.4)
        L = L + d * (texture / 100.0) * 0.55
    if clarity:
        r = max(h, w) / 25.0
        d = L - blur_large(L, r)
        mid = 1 - (2 * np.clip(L, 0, 1) - 1) ** 4       # mid-tones get most of it, ends little
        L = L + d * (clarity / 100.0) * 0.5 * mid
    lab[..., 0] = L
    lab[..., 1:3] = c0
    return _lab_to_srgb_gamut(lab)


# ---------------------------------------------------------------- camera-style looks (step H)
# Our own matrix/tone looks. NOT Adobe/Canon/Nikon camera profiles and not a copy of them.
# name: (lightness contrast 0..1, global chroma gain, {band: chroma gain})
PROFILES = {
    "Neutral": (0.0, 1.0, {}),
    "Standard": (0.18, 1.06, {}),
    "Vivid": (0.18, 1.10, {"Red": 1.03, "Yellow": 1.05, "Green": 1.08, "Aqua": 1.08, "Blue": 1.08}),
    "Portrait": (0.06, 0.96, {"Orange": 0.93, "Red": 0.95}),
    "Landscape": (0.26, 1.12, {"Green": 1.15, "Aqua": 1.12, "Blue": 1.15, "Yellow": 1.06}),
    "Flat": (-0.22, 0.88, {}),
}


def profile_names():
    return list(PROFILES)


def camera_profile_v2(c, name):
    spec = PROFILES.get(str(name))
    if not spec or str(name) == "Neutral":
        return c
    k, cg, bands = spec
    lab = srgb_to_oklab(np.clip(c, 0, 1))
    L, C, h = _lab_to_lch(lab)
    if k:
        # smooth S around mid grey (k>0 adds contrast, k<0 flattens); endpoints stay put
        x = np.clip(L, 0, 1)
        s_curve = x + k * (x - 0.5) * (1 - (2 * x - 1) ** 2) * 1.2 * np.sign(1)
        L = np.where((L >= 0) & (L <= 1), s_curve, L)
    gain = np.full_like(C, cg)
    if bands:
        grid = np.linspace(0, 360, 1441, dtype=F32)
        wg = band_weights(grid % 360.0)
        bg = np.array([bands.get(n, 1.0) for n in BAND_ORDER], dtype=F32)
        lut = (wg * bg).sum(-1)
        hq = h * 4.0
        i0 = np.clip(hq.astype(np.int32), 0, 1439)
        gain = gain * (lut[i0] * (1 - (hq - i0)) + lut[i0 + 1] * (hq - i0))
    return _lab_to_srgb_gamut(_lch_to_lab(L, C * gain, h))
