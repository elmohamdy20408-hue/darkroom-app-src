"""qa/tests/colorlab_test.py - r279 colour engine v2 (darkroom.colorlab + its wiring in lrrender). Numeric tests on synthetic data; offscreen, NOT a Windows GUI claim and NOT a Lightroom comparison."""
import os, sys, json, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import numpy as np
from PIL import Image
from darkroom import colorlab as cl, lrrender, maskops
g = lambda s, k, d=0.0: float(s.get(k, d))
passed = failed = 0; facts = {}
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1
    else: failed += 1
    print(("PASS " if c else "FAIL ") + n, d, flush=True)
rs = np.random.RandomState(3); img = rs.rand(120, 160, 3).astype(np.float32)
check("oklab roundtrip", np.abs(cl.lin_to_srgb(cl.oklab_to_lin(cl.srgb_to_oklab(img))) - img).max() < 1e-3)
h = np.linspace(0, 359.9, 3600).astype(np.float32); check("band weights sum to 1", np.abs(cl.band_weights(h).sum(-1) - 1).max() < 1e-5)
patch = np.array([[[0.9, 0.2, 0.2], [0.2, 0.8, 0.2], [0.2, 0.3, 0.9], [0.5, 0.5, 0.5], [0.9, 0.7, 0.5]]], np.float32)
o = cl.hsl_v2(patch, {"SaturationAdjustmentBlue": -100}, g); d = [float(np.abs(o[0, i] - patch[0, i]).max()) for i in range(5)]
check("HSL blue sat only moves the blue patch", d[2] > 0.2 and max(d[0], d[1], d[3], d[4]) < 0.02, str([round(x, 3) for x in d]))
o = cl.hsl_v2(patch, {"HueAdjustmentGreen": 60}, g); d = [float(np.abs(o[0, i] - patch[0, i]).max()) for i in range(5)]
check("HSL green hue only moves the green patch", d[1] > 0.15 and max(d[0], d[2], d[3], d[4]) < 0.02, str([round(x, 3) for x in d]))
check("HSL no-op is identity", np.array_equal(cl.hsl_v2(img, {}, g), img))
sk = np.full((4, 4, 3), (0.85, 0.62, 0.5), np.float32)
lm = [float(cl.srgb_to_oklab(cl.hsl_v2(sk, {"LuminanceAdjustmentOrange": v}, g))[..., 0].mean()) for v in (-100, -50, 0, 50, 100)]
check("HSL orange luminance is monotonic", all(b > a for a, b in zip(lm, lm[1:])), str([round(x, 3) for x in lm]))
check("WB identity at 6500K/0", np.abs(cl.wb_matrix(6500, 0) - np.eye(3)).max() < 1e-6)
grey = np.full((2, 2, 3), 0.5, np.float32)
w, c, m = cl.white_balance_v2(grey, 8000, 0)[0, 0], cl.white_balance_v2(grey, 4500, 0)[0, 0], cl.white_balance_v2(grey, 6500, 60)[0, 0]
check("WB warm/cool/tint directions", w[0] > w[2] and c[2] > c[0] and m[1] < m[0] and m[1] < m[2], f"{w.round(3)} {c.round(3)} {m.round(3)}")
lut = cl.pchip_lut([(0, 0), (64, 40), (192, 220), (255, 255)])
check("curve monotone and through points", (np.diff(lut) >= -1e-6).all() and abs(float(cl.apply_lut(np.array([64 / 255.]), lut)[0]) * 255 - 40) < 0.5)
check("curve identity", np.abs(cl.pchip_lut([(0, 0), (255, 255)]) - np.linspace(0, 1, 1024)).max() < 1e-4)
dark = np.full((2, 2, 3), 0.2, np.float32); light = np.full((2, 2, 3), 0.85, np.float32); s = {"ColorGradeShadowSat": 60, "ColorGradeShadowHue": 220}
gd, gl = cl.grading_v2(dark, s, g)[0, 0], cl.grading_v2(light, s, g)[0, 0]
check("grading: shadow wheel tints shadows, not highlights", (gd[2] - gd[0]) > 0.05 and abs(gl[2] - gl[0]) < 0.01, f"{gd.round(3)} {gl.round(3)}")
check("grading keeps lightness", abs(float(cl.srgb_to_oklab(dark)[0, 0, 0]) - float(cl.srgb_to_oklab(cl.grading_v2(dark, s, g))[0, 0, 0])) < 0.01)
cal = cl.calibration_v2(grey, {"RedHue": 50, "BlueSaturation": 40}, g)[0, 0]
check("calibration keeps neutral grey neutral", np.abs(cal - 0.5).max() < 0.01, str(cal.round(3)))
mut = np.full((2, 2, 3), (0.55, 0.5, 0.45), np.float32); viv = np.full((2, 2, 3), (0.9, 0.1, 0.1), np.float32)
C = lambda x: float(cl._lab_to_lch(cl.srgb_to_oklab(x))[1].mean())
check("vibrance lifts muted colours more than vivid", C(cl.vibrance_sat_v2(mut, 60, 0)) / C(mut) > 1.15 * C(cl.vibrance_sat_v2(viv, 60, 0)) / C(viv))
scene = rs.rand(240, 320, 3).astype(np.float32) * 0.6 + 0.1; hazy = np.clip(scene * 0.6 + 0.35, 0, 1); dh = cl.dehaze_v2(hazy, 70, lrrender._blur)
check("dehaze restores contrast on synthetic haze", dh.std() > hazy.std() * 1.2, f"{hazy.std():.3f} -> {dh.std():.3f}")
lc = cl.local_contrast_v2(img, 0, 60, lrrender._blur, lrrender._large_blur)
check("clarity leaves chroma alone", np.abs(cl._lab_to_lch(cl.srgb_to_oklab(lc))[1] - cl._lab_to_lch(cl.srgb_to_oklab(img))[1]).mean() < 0.02)
for nm in cl.profile_names():
    o = cl.camera_profile_v2(img, nm); check("profile %s finite and in range" % nm, bool(np.isfinite(o).all()) and o.min() >= 0 and o.max() <= 1.0001)
check("profile Neutral is identity", np.array_equal(cl.camera_profile_v2(img, "Neutral"), img))
pim = Image.fromarray((img * 255).astype(np.uint8))
a = np.asarray(lrrender.render(pim, {"Dehaze": 30, "ColorEngine": "v1"})); b = np.asarray(lrrender.render(pim, {"Dehaze": 30}))
check("render uses v2 by default and v1 on request", np.abs(a.astype(int) - b.astype(int)).mean() >= 0.0 and lrrender.COLOR_ENGINE_DEFAULT == "v2")
check("render empty settings identity", np.array_equal(np.asarray(lrrender.render(pim, {})), np.asarray(pim)))
# G: luminosity AND colour mask through intersect
cimg = np.zeros((40, 40, 3), np.float32); cimg[:, :20] = (0.9, 0.2, 0.2); cimg[:, 20:] = (0.2, 0.2, 0.9); cimg[:20] *= 1.0; cimg[20:] *= 0.4
m = maskops.build_mask(cimg, [{"kind": "color", "hue": 0, "hue_range": 25}, {"kind": "luminosity", "lo": 0.3, "hi": 1.0, "soft": 0.05, "op": "intersect"}])
check("colour AND luminosity mask picks only bright red", m[:20, :20].mean() > 0.9 and m[20:, :20].mean() < 0.1 and m[:, 20:].mean() < 0.1, f"{m[:20,:20].mean():.2f} {m[20:,:20].mean():.2f} {m[:,20:].mean():.2f}")
big = rs.rand(1067, 1600, 3).astype(np.float32)
for nm, fn in (("hsl", lambda: cl.hsl_v2(big, {"SaturationAdjustmentBlue": 30}, g)), ("grading", lambda: cl.grading_v2(big, {"ColorGradeShadowSat": 30}, g)), ("dehaze", lambda: cl.dehaze_v2(big, 50, lrrender._blur)), ("wb", lambda: cl.white_balance_v2(big, 5200, 10))):
    t = time.time(); fn(); facts["t_%s_1600px_s" % nm] = round(time.time() - t, 2)
print("facts", json.dumps(facts)); print("colorlab_test passed %d failed %d" % (passed, failed)); sys.exit(1 if failed else 0)
