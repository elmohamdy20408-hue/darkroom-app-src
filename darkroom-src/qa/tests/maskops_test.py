"""qa/tests/maskops_test.py - numeric tests for darkroom.maskops (new in r272; canonical tests untouched).
Run: python qa/tests/maskops_test.py   (exit 0 only if every check passes)"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import numpy as np
from darkroom import maskops
R = []
def check(n, ok, d=""):
    R.append((n, bool(ok), d)); print(("PASS " if ok else "FAIL ") + n + (" " + d if d else ""))

H, W = 60, 80
img = np.zeros((H, W, 3), np.float32)
img[:, :20] = (0.9, 0.1, 0.1)    # red
img[:, 20:40] = (0.1, 0.8, 0.1)  # green
img[:, 40:60] = (0.1, 0.1, 0.9)  # blue
img[:, 60:] = (0.5, 0.5, 0.5)    # grey
# colour range
m = maskops.color_range_mask(img, 0.0, 20, soft=10)
check("color.red_in", m[30, 10] > 0.99, f"{m[30,10]:.2f}")
check("color.green_out", m[30, 30] < 0.01 and m[30, 50] < 0.01)
check("color.grey_out", m[30, 70] < 0.01, "grey (undefined hue) must not match a hue mask: %.2f" % m[30, 70])
mg = maskops.color_range_mask(img, 120.0, 20, sat_min=0.3)
check("color.green_sat_gate", mg[30, 30] > 0.99 and mg[30, 70] < 0.01)
mw = maskops.color_range_mask(np.full((4, 4, 3), (0.9, 0.1, 0.1), np.float32), 350.0, 20, soft=10)  # wrap: 350 vs red(0) is 10 deg
check("color.hue_wraparound", mw.min() > 0.99, f"{mw.min():.2f}")
# luminosity
lum = np.tile(np.linspace(0, 1, W, dtype=np.float32)[None, :, None], (H, 1, 3))
ml = maskops.spec_mask(lum, {"kind": "luminosity", "lo": 0.7, "hi": 1.0, "soft": 0.05})
check("lum.highlights", ml[:, -1].min() > 0.99 and ml[:, 0].max() < 0.01 and ml[:, 40].max() < 0.01)
check("lum.invert", maskops.spec_mask(lum, {"kind": "luminosity", "lo": 0.7, "hi": 1.0, "invert": True})[:, 0].min() > 0.99)
# radial + linear
rd = {"kind": "radial", "Top": 0.25, "Bottom": 0.75, "Left": 0.25, "Right": 0.75, "Feather": 20}
mr = maskops.spec_mask(img, rd)
check("radial.center_edge", mr[H // 2, W // 2] > 0.95 and mr[1, 1] < 0.05, f"{mr[H//2,W//2]:.2f} {mr[1,1]:.2f}")
check("radial.invert", maskops.spec_mask(img, dict(rd, invert=True))[1, 1] > 0.95)
ln = {"kind": "linear", "ZeroX": 0.0, "ZeroY": 0.5, "FullX": 1.0, "FullY": 0.5}
mln = maskops.spec_mask(img, ln)
check("linear.ramp", mln[:, 0].max() < 0.1 and mln[:, -1].min() > 0.9)
# combine
a = {"kind": "color", "hue": 0.0, "hue_range": 20}
both = maskops.build_mask(img, [a, {"kind": "color", "hue": 120.0, "hue_range": 20}])
check("op.add_union", both[30, 10] > 0.99 and both[30, 30] > 0.99 and both[30, 50] < 0.01)
sub = maskops.build_mask(img, [{"kind": "radial", "Top": 0, "Bottom": 1, "Left": 0, "Right": 1, "Feather": 0}, dict(a, op="subtract")])
check("op.subtract", sub[30, 10] < 0.01 and sub[30, 30] > 0.5, f"{sub[30,10]:.2f} {sub[30,30]:.2f}")
inter = maskops.build_mask(img, [{"kind": "luminosity", "lo": 0.0, "hi": 1.0}, dict(a, op="intersect")])
check("op.intersect", inter[30, 10] > 0.99 and inter[30, 30] < 0.01)
only_sub = maskops.build_mask(img, [dict(a, op="subtract")])
check("op.lone_subtract_is_inverse", only_sub[30, 10] < 0.01 and only_sub[30, 30] > 0.99)
check("op.empty", maskops.build_mask(img, []).max() == 0.0)
for bad in ({"kind": "nope"}, dict(a, op="xor")):
    try: maskops.build_mask(img, [bad]); check("reject." + str(bad), False)
    except ValueError: check("reject." + str(bad), True)
# blend
def fn(c, s): return np.clip(c + s["Add"], 0, 1)
out = maskops.apply_masked(img, [a], {"Add": 0.05}, fn)
check("apply.only_red_changes", abs(out[30, 10, 0] - 0.95) < 1e-4 and np.allclose(out[30, 30], img[30, 30]))
out2 = maskops.apply_masked(img, [a], {"Add": 0.05}, fn, opacity=0.5)
check("apply.opacity", abs(out2[30, 10, 0] - 0.925) < 1e-3)
check("apply.noop_without_subset", maskops.apply_masked(img, [a], {}, fn) is img)
bad = [n for n, ok, _ in R if not ok]
print("%d/%d passed" % (len(R) - len(bad), len(R)))
sys.exit(1 if bad else 0)
