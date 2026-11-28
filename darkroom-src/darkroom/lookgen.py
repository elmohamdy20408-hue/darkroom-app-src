"""Generate new original looks on demand (unbounded: any seed gives a new batch).

Each candidate is a random parametric grade rendered through the real engine on four built-in synthetic reference images
(skin-tone portrait, green landscape, high-key, low-key). A candidate is kept only if it is undamaged (no new clipping,
not flat, not near-black/white, not over-saturated) and at least MIN_DE (RMS dE in Lab, 24x16 grid) away from every
preset already in the library and every look generated before it. English names are unique across the library.
The reference images are synthetic, so distances here are measured on them, not on the 4 real photos used for the shipped 8,000."""
from __future__ import annotations
import json, os
import numpy as np
from PIL import Image
from . import lrrender

MIN_DE = 8.0
W, H = 96, 64
COLORS = ["Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta"]
ADJ = ["Amber", "Velvet", "Silver", "Coastal", "Midnight", "Honey", "Dusty", "Crisp", "Quiet", "Golden", "Frosted", "Lush", "Smoky", "Pastel", "Bold", "Gentle", "Faded", "Rich", "Misty", "Radiant", "Warm", "Cool", "Soft", "Deep", "Clear", "Vintage", "Studio", "Urban", "Nordic", "Desert"]
NOUN = ["Morning", "Harbor", "Street", "Orchard", "Portrait", "Meadow", "Terrace", "Cinema", "Sunset", "Forest", "Market", "Skyline", "Garden", "Canyon", "Lantern", "Boulevard", "Tide", "Journal", "Window", "Summit", "Bakery", "Festival", "Rooftop", "Library", "Station", "Lagoon", "Gallery", "Trail", "Atelier", "Voyage"]
SUF = ["Edit", "Grade", "Tone", "Look", "Print", "Mood", "Study", "Series", "Story", "Reel"]


def references() -> list[Image.Image]:
    rng = np.random.default_rng(1234); out = []
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); tex = lambda s: rng.normal(0, s, (H, W, 1)).astype(np.float32)
    # 1 portrait-like: skin disc on a muted blue-grey wall
    a = np.zeros((H, W, 3), np.float32); a[:] = (120, 135, 150) + tex(4) + (yy[..., None] / H) * 25
    r = ((xx - 48) ** 2 / 600 + (yy - 32) ** 2 / 700) < 1; a[r] = (214, 160, 130) + tex(3)[r]
    a[:, :14] = (150, 60, 55)
    out.append(a)
    # 2 landscape: sky, hills, grass
    a = np.zeros((H, W, 3), np.float32); sky = yy < 26; a[sky] = (110, 160, 215); a[~sky] = (70, 140, 60)
    a[(yy > 20) & (yy < 30) & (xx % 40 < 24)] = (90, 105, 85); a += tex(5); a[(xx > 60) & (yy > 40)] = (150, 120, 80); out.append(a)
    # 3 high key
    a = np.zeros((H, W, 3), np.float32); a[:] = (215, 212, 205) + tex(3) + (xx[..., None] / W) * 25; a[20:48, 30:70] = (180, 190, 205); a[40:60, 5:25] = (235, 200, 190); out.append(a)
    # 4 low key
    a = np.zeros((H, W, 3), np.float32); a[:] = (45, 42, 50) + tex(4); a[10:30, 55:90] = (170, 120, 70); a[40:60, 10:50] = (60, 90, 120); a[(xx - 20) ** 2 + (yy - 20) ** 2 < 120] = (200, 190, 160); out.append(a)
    return [Image.fromarray(np.clip(x, 0, 255).astype(np.uint8)) for x in out]


def _lab(rgb):
    c = rgb.astype(np.float32) / 255; c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]], np.float32)
    xyz = c @ M.T / np.array([0.95047, 1, 1.08883], np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


class Guard:
    def __init__(self, refs):
        self.refs = refs; self.src = np.stack([np.asarray(r) for r in refs])
        self.sblk = (self.src.max(-1) <= 3).mean((1, 2)); self.swht = (self.src.min(-1) >= 252).mean((1, 2))

    def describe(self, settings):
        """-> (descriptor, undamaged, quality) ; quality: lower is better."""
        F = np.stack([np.asarray(lrrender.render(r, settings).convert("RGB")) for r in self.refs])
        lum = F[..., 0] * 0.2126 + F[..., 1] * 0.7152 + F[..., 2] * 0.0722
        clipw = max(((F.max(-1) <= 3).mean((1, 2)) - self.sblk).max(), ((F.min(-1) >= 252).mean((1, 2)) - self.swht).max())
        std = lum.std((1, 2)); mean = lum.mean((1, 2)); msat = ((F.max(-1).astype(np.float32) - F.min(-1)) / np.maximum(F.max(-1), 1)).mean((1, 2))
        ok = not (clipw > 0.05 or std.min() < 8 or mean.min() < 28 or mean.max() > 228 or msat.max() > 0.85)
        q = clipw * 10 + abs(std.mean() - 48) / 48 + abs(mean.mean() - 118) / 118
        d = _lab(F.astype(np.float32).reshape(len(F), 16, 4, 24, 4, 3).mean((2, 4))).astype(np.float32).reshape(-1)
        return d, ok, q


def sample(r: np.random.Generator) -> dict:
    s = {"WhiteBalance": "Custom", "Temperature": int(np.clip(r.normal(6500, 900), 3800, 9500)), "Tint": int(np.clip(r.normal(0, 14), -45, 45))}
    s["Exposure2012"] = round(float(np.clip(r.normal(0.1, 0.35), -0.9, 1.0)), 2); s["Contrast2012"] = int(np.clip(r.normal(5, 22), -55, 60))
    s["Highlights2012"] = int(np.clip(r.normal(-25, 30), -90, 40)); s["Shadows2012"] = int(np.clip(r.normal(20, 30), -50, 80))
    s["Whites2012"] = int(np.clip(r.normal(0, 18), -50, 40)); s["Blacks2012"] = int(np.clip(r.normal(0, 18), -50, 40))
    s["Vibrance"] = int(np.clip(r.normal(8, 22), -50, 60)); s["Saturation"] = int(np.clip(r.normal(-3, 20), -60, 40))
    if r.random() < 0.6: s["Clarity2012"] = int(np.clip(r.normal(0, 18), -45, 45))
    if r.random() < 0.8:
        y1 = int(np.clip(64 + r.uniform(-8, 8) - r.uniform(0, 22), 20, 110)); y2 = int(np.clip(192 + r.uniform(-8, 8) + r.uniform(0, 22), 150, 235))
        s["ToneCurvePV2012"] = [0, int(r.uniform(0, 45)), 64, y1, 192, y2, 255, int(r.uniform(215, 255))]
    for c in r.choice(COLORS, r.integers(0, 6), replace=False):
        s["HueAdjustment" + c] = int(np.clip(r.normal(0, 30), -70, 70)); s["SaturationAdjustment" + c] = int(np.clip(r.normal(0, 35), -80, 60)); s["LuminanceAdjustment" + c] = int(np.clip(r.normal(0, 22), -50, 50))
    for z in ("Shadow", "Midtone", "Highlight"):
        if r.random() < 0.75:
            s["ColorGrade%sHue" % z] = int(r.integers(0, 360)); s["ColorGrade%sSat" % z] = int(r.uniform(4, 45)); s["ColorGrade%sLum" % z] = int(np.clip(r.normal(0, 12), -30, 30))
    if r.random() < 0.18:
        s["ConvertToGrayscale"] = True
        for c in COLORS: s["GrayMixer" + c] = int(np.clip(r.normal(0, 30), -80, 80))
    if r.random() < 0.3: s["PostCropVignetteAmount"] = -int(r.uniform(5, 35)); s["PostCropVignetteMidpoint"] = int(r.uniform(35, 70)); s["PostCropVignetteFeather"] = 70
    if r.random() < 0.2: s["GrainAmount"] = int(r.uniform(8, 40)); s["GrainSize"] = int(r.uniform(20, 45)); s["GrainFrequency"] = 50
    return s


def _pkey(name, settings) -> str:
    import hashlib
    return hashlib.sha1((name + "\0" + json.dumps(settings, sort_keys=True, default=str)).encode("utf-8")).hexdigest()[:20]


def library_descriptors(presets, guard: Guard, cache_path: str | None = None, progress=None, cancel=None, extra: dict | None = None) -> np.ndarray | None:
    """Descriptors of the existing presets [(name, settings)] on the synthetic references. The disk cache is per preset (name + settings hash,
    float16), so only presets that were never seen are rendered: the first call costs about two minutes for 8,000 presets, later calls seconds."""
    dim = len(guard.refs) * 16 * 24 * 3; keys = [_pkey(n, s) for n, s in presets]; have = {}
    if cache_path and os.path.exists(cache_path):
        try:
            z = np.load(cache_path, allow_pickle=False)
            if int(z["dim"]) == dim:
                have = {k: i for i, k in enumerate(z["keys"].tolist())}; old = z["d"]
        except Exception:
            have = {}
    D = np.zeros((len(presets), dim), np.float32); todo = []
    for i, k in enumerate(keys):
        if k in have: D[i] = old[have[k]]
        else: todo.append(i)
    for c, i in enumerate(todo):
        if cancel and cancel(): return None
        n, st = presets[i]
        try: D[i] = guard.describe(st if st else {})[0]
        except Exception: D[i] = 1e4          # unrenderable preset: never blocks a new look
        if progress and c % 100 == 0: progress(c, len(todo))
    if cache_path and todo:
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            np.savez(cache_path + ".tmp.npz", d=D.astype(np.float16), keys=np.array(keys), dim=np.array(dim)); os.replace(cache_path + ".tmp.npz", cache_path)
        except OSError:
            pass
    return D


def generate(count: int, seed: int, lib_desc: np.ndarray, taken_names: set, guard: Guard | None = None, progress=None, cancel=None, max_tries: int | None = None):
    """-> list of {"name","settings"}; stops at `count`, or after max_tries candidates (default 60 x count). Deterministic for a given seed and library."""
    guard = guard or Guard(references()); r = np.random.default_rng(seed); npx = lib_desc.shape[1] / 3
    T2 = MIN_DE * MIN_DE * npx; A = lib_desc.astype(np.float32); sq = (A ** 2).sum(1); newD = []; out = []; taken = {t.lower() for t in taken_names}
    tries = 0; limit = max_tries or max(200, count * 60)
    while len(out) < count and tries < limit:
        if cancel and cancel(): break
        tries += 1; s = sample(r)
        try: d, ok, _q = guard.describe(s)
        except Exception: continue
        if not ok: continue
        if len(A) and (sq + (d ** 2).sum() - 2 * (A @ d)).min() < T2: continue
        if newD and (((np.asarray(newD) - d) ** 2).sum(1)).min() < T2: continue
        k = int(r.integers(0, 1_000_000))
        for j in range(100000):
            kk = k + j; nm = "%s %s" % (ADJ[kk % len(ADJ)], NOUN[(kk // len(ADJ)) % len(NOUN)])
            if nm.lower() in taken: nm = "%s %s" % (nm, SUF[(kk // 900) % len(SUF)])
            if nm.lower() in taken: nm = "%s %d" % (nm, 2 + j)       # last resort, still unique
            if nm.lower() not in taken: break
        taken.add(nm.lower()); st = dict(s); st["internalName"] = nm; st["title"] = nm
        newD.append(d); out.append({"name": nm, "settings": st})
        if progress: progress(len(out), count)
    return out, tries
