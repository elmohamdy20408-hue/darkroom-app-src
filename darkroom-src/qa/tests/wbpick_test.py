"""wbpick tests: eyedropper makes the sampled colour neutral under the real render; clipping overlay marks the right pixels."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import numpy as np
from PIL import Image
from darkroom import wbpick, lrrender
ok = fail = 0
def check(n, c, d=""):
    global ok, fail
    if c: ok += 1; print("PASS", n, d)
    else: fail += 1; print("FAIL", n, d)
for (t, ti, base) in ((5000, 20, 0.5), (8000, -30, 0.4), (5200, 0, 0.4), (6500, 40, 0.3)):
    # a grey card seen through a known colour cast
    s0 = {"WhiteBalance": "Custom", "Temperature": float(t), "Tint": float(ti)}
    img = Image.fromarray(np.full((8, 8, 3), int(base * 255), np.uint8))
    cast = np.asarray(lrrender.render(img, s0))[0, 0] / 255.0
    temp, tint, res = wbpick.solve(cast)
    fixed = np.asarray(lrrender.render(Image.fromarray((np.tile(cast, (8, 8, 1)) * 255 + 0.5).astype(np.uint8)),
                                       {"WhiteBalance": "Custom", "Temperature": temp, "Tint": tint}))[0, 0].astype(int)
    check(f"cast T={t} tint={ti}: sample becomes neutral", int(fixed.max() - fixed.min()) <= 4, f"-> T={temp:.0f} tint={tint:.1f} rgb={fixed.tolist()}")
c42 = np.asarray(lrrender.render(Image.fromarray(np.full((8, 8, 3), 102, np.uint8)), {"WhiteBalance": "Custom", "Temperature": 4200.0}))[0, 0] / 255.0
check("cast beyond the slider range reports a residual instead of pretending", wbpick.solve(c42)[2] > 0.02, f"residual {wbpick.solve(c42)[2]:.3f}")
check("already neutral stays near 6500/0", abs(wbpick.solve((0.5, 0.5, 0.5))[0] - 6500) < 60 and abs(wbpick.solve((0.5, 0.5, 0.5))[1]) < 2)
try:
    wbpick.solve((0, 0, 0)); check("black sample is refused", False)
except ValueError:
    check("black sample is refused", True)
try:
    wbpick.solve((1.0, 0.9, 0.8)); check("clipped sample is refused", False)
except ValueError:
    check("clipped sample is refused", True)
a = np.full((10, 10, 3), 0.5, np.float32); a[0, 0] = 1.0; a[1, 1] = (0.2, 1.0, 0.2); a[2, 2] = 0.0; a[3, 3] = (0.0, 0.0, 0.05)
o, b, c = wbpick.clipping_overlay(a)
check("blown pixels red", tuple(o[0, 0]) == (1, 0, 0) and tuple(o[1, 1]) == (1, 0, 0))
check("crushed pixels blue, midtones untouched", tuple(o[2, 2]) == (0, 0.25, 1) and tuple(o[3, 3]) != (0, 0.25, 1) and tuple(o[5, 5]) == (0.5, 0.5, 0.5))
check("fractions", abs(b - 0.02) < 1e-6 and abs(c - 0.01) < 1e-6, f"{b} {c}")
print(f"{ok}/{ok+fail}"); sys.exit(1 if fail else 0)
