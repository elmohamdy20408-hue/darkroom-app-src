"""qa/tests/ai_edge_test.py - r274 AI select edge controls (Expand/Contract, Feather, Snap to image). Needs onnxruntime + models (skips if absent)."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from darkroom import aiselect, maskops
ok, why = aiselect.availability()
if not ok:
    print("SKIP ai_edge_test: " + why); sys.exit(0)
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))
# image: grey background with a bright disc (soft-ish edge), the click lands on the disc
H, W = 400, 600
yy, xx = np.mgrid[0:H, 0:W]
r = np.hypot(xx - 300, yy - 200)
img = np.full((H, W, 3), 60, np.uint8)
disc = np.clip((90 - r) / 2.0, 0, 1)
for c, v in enumerate((230, 60, 60)): img[..., c] = (60 + (v - 60) * disc).astype(np.uint8)
sp = aiselect.segment(img, [(0.5, 0.5)])
m0 = aiselect.spec_to_mask(sp, (H, W)); a0 = float(m0.sum())
check("baseline mask covers about the disc", 0.7 * np.pi * 90 ** 2 < a0 < 1.5 * np.pi * 90 ** 2, a0)
mg = aiselect.spec_to_mask(dict(sp, grow=20), (H, W), img); mc = aiselect.spec_to_mask(dict(sp, grow=-20), (H, W), img)
check("expand grows the mask", float(mg.sum()) > a0 * 1.02, (float(mg.sum()), a0))
check("contract shrinks the mask", float(mc.sum()) < a0 * 0.98, (float(mc.sum()), a0))
mf = aiselect.spec_to_mask(dict(sp, feather=40), (H, W), img)
edge = lambda m: float(((m > 0.05) & (m < 0.95)).sum())
check("feather widens the soft edge", edge(mf) > edge(m0) * 1.5, (edge(mf), edge(m0)))
ms = aiselect.spec_to_mask(dict(sp, snap=1.0), (H, W), img)
truth = disc > 0.5
def iou(m): b = m > 0.5; return float((b & truth).sum() / max(1, (b | truth).sum()))
check("snap keeps a good overlap with the true disc", iou(ms) > 0.9, iou(ms))
check("snap result is a valid mask", ms.shape == (H, W) and ms.dtype == np.float32 and 0.0 <= float(ms.min()) and float(ms.max()) <= 1.0)
check("no edge keys = unchanged result", np.allclose(aiselect.spec_to_mask(dict(sp), (H, W), img), m0))
check("maskops passes the image for snap", np.allclose(maskops.build_mask(img.astype(np.float32) / 255.0, [dict(sp, snap=1.0)]), aiselect.spec_to_mask(dict(sp, snap=1.0), (H, W), img.astype(np.float32) / 255.0), atol=1e-4))
check("old spec without keys still decodes without img", aiselect.spec_to_mask(sp, (H, W)).shape == (H, W))
print("ai_edge_test: %d passed, %d failed" % (passed, failed)); sys.exit(1 if failed else 0)
