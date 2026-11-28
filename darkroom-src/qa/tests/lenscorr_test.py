"""Lens correction tests. The lensfunpy comparison runs only when lensfunpy is installed (test oracle, never bundled)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
import numpy as np
from PIL import Image
from darkroom import lenscorr as L
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("PASS", name, extra)
    else: fail += 1; print("FAIL", name, extra)

LENS = "Canon EF 24-70mm f/2.8L II USM"
lens = L.find_lens(LENS, 1.0)
check("db loads and finds lens", lens is not None and len(L.load_db()["lenses"]) > 1000)
check("unknown lens is not guessed", L.find_lens("Nonexistent 50mm") is None and L.find_lens("") is None)
spec = {"lens_on": 1, "lens_key": f"{lens[0]}|{lens[1]}", "lens_f": 24.0, "lens_ap": 2.8, "lens_dist": 1000.0, "lens_crop": 1.0}
# synthetic: a distorted grid -> correction straightens it (lines of the grid become straighter)
W, H = 600, 400
yy, xx = np.mgrid[0:H, 0:W]
grid = (((xx % 50) < 3) | ((yy % 50) < 3)).astype(np.float32)
img = np.stack([grid] * 3, -1)
off = L.apply_array(img, {**spec, "lens_on": 0})
check("off is identity", off is img)
out = L.apply_array(img, {**spec, "lens_do_vig": 0, "lens_do_ca": 0})
check("distortion changes the picture", float(np.abs(out - img).mean()) > 1e-3)
# centre pixel stays, shape stays
check("shape kept", out.shape == img.shape)
flat = np.full((H, W, 3), 0.2, np.float32)
v = L.apply_array(flat, {**spec, "lens_do_dist": 0, "lens_do_ca": 0})
check("vignette: corners brightened, centre unchanged", v[0, 0, 0] > v[H // 2, W // 2, 0] * 1.5 and abs(v[H // 2, W // 2, 0] - 0.2) < 0.01, f"corner={v[0,0,0]:.3f}")
check("no focal length: no change", L.apply_array(flat, {**spec, "lens_f": 0}) is flat)
check("auto_spec on EXIF-less image is None", L.auto_spec(Image.new("RGB", (10, 10))) is None)
# EXIF round trip
im = Image.new("RGB", (60, 40))
ex = Image.Exif(); ex[0x010F] = "Canon"; ex[0x0110] = "Canon EOS 5D Mark III"
sub = ex.get_ifd(0x8769); sub[0xA434] = LENS; sub[0x920A] = 35.0; sub[0x829D] = 4.0
ex[0x8769] = sub
import tempfile; p = os.path.join(tempfile.mkdtemp(), "_lens_exif.jpg"); im.save(p, exif=ex)
a = L.auto_spec(Image.open(p))
check("EXIF match gives a spec", a is not None and a["lens_f"] == 35.0 and a["lens_ap"] == 4.0, str(a))
try:
    import lensfunpy
    db = lensfunpy.Database(); cam = db.find_cameras("Canon", "Canon EOS 5D Mark III")[0]
    ll = db.find_lenses(cam, "Canon", LENS)[0]
    for (w, h, f) in ((400, 300, 24), (400, 267, 35), (300, 400, 50), (400, 400, 70)):
        m = lensfunpy.Modifier(ll, 1.0, w, h); m.initialize(f, 2.8, 1000.0, scale=1.0)
        ref = m.apply_subpixel_geometry_distortion()
        mine = L.source_maps(lens, 1.0, w, h, f)
        e = max(float(np.hypot(*(mine[c] - ref[..., c, :]).transpose(2, 0, 1)).mean()) for c in range(3))
        check(f"matches lensfun geometry+TCA {w}x{h} f={f}", e < 0.1, f"mean err {e:.3f}px")
    m = lensfunpy.Modifier(ll, 1.0, 600, 400); m.initialize(35, 4, 2.0, scale=1.0)
    t = np.full((400, 600, 3), 40, np.uint8); m.apply_color_modification(t)
    g = L.vignette_gain(lens, 1.0, 600, 400, 35, 4, 2.0)
    check("matches lensfun vignetting", float(np.abs(g - t[..., 1] / 40.0).max()) < 0.08)
except ImportError:
    print("SKIP lensfunpy comparison (not installed)")
print(f"{ok}/{ok+fail}")
sys.exit(1 if fail else 0)
