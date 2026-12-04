"""aimask-check.py - proof step for the learned masks (feature 4 v2).

Runs the shipped code path only (darkroom.maskops -> darkroom.aimask), on a real photo, on Windows.
Prints one line per mask kind and a single VERDICT line at the end.

  python aimask-check.py <photo.jpg> [--expect-sky]

Exit code 0 on PASS. CI must gate on the VERDICT text, not the exit code alone.
"""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "darkroom-src"))
from PIL import Image                      # noqa: E402
from darkroom import maskops, aimask       # noqa: E402


def main(argv):
    if not argv:
        print("usage: aimask-check.py <photo.jpg> [--expect-sky]")
        return 2
    path = argv[0]
    expect_sky = "--expect-sky" in argv
    im = Image.open(path).convert("RGB")
    if max(im.size) > 1600:
        k = 1600.0 / max(im.size)
        im = im.resize((int(im.size[0] * k), int(im.size[1] * k)), Image.LANCZOS)
    a = np.asarray(im, np.float32) / 255.0
    print("photo %s  %dx%d" % (os.path.basename(path), a.shape[1], a.shape[0]))
    print("onnxruntime %s" % ("present" if aimask.onnx_available() else "MISSING"))
    print("selfie model %s" % aimask.selfie_path().name)
    print("face model %s" % aimask.face_path().name)
    print("sky model on disk: %s (%s)" % (aimask.sky_ready(), aimask.sky_path()))

    cov = {}
    for kind in ("skin", "hair", "clothes"):
        m = maskops.build_mask(a, [{"kind": kind, "op": "add"}])
        cov[kind] = float((m > 0.5).mean())
        print("%-8s coverage %.4f  max %.3f" % (kind, cov[kind], float(m.max())))

    if aimask.sky_ready():
        m = maskops.build_mask(a, [{"kind": "sky", "op": "add"}])
        cov["sky"] = float((m > 0.5).mean())
        print("%-8s coverage %.4f  max %.3f" % ("sky", cov["sky"], float(m.max())))
    else:
        try:
            maskops.build_mask(a, [{"kind": "sky", "op": "add"}])
            print("sky      ERROR: no NeedsDownload and no model")
            return 1
        except aimask.NeedsDownload as e:
            print("sky      needs the one-time download as designed (%s)" % e)

    ok = []
    ok.append(("skin found", cov["skin"] > 0.005))
    ok.append(("hair found", cov["hair"] > 0.002))
    ok.append(("clothes found", cov["clothes"] > 0.002))
    ok.append(("no full-frame skin", cov["skin"] < 0.75))
    if expect_sky:
        ok.append(("sky found", cov.get("sky", 0.0) > 0.02))
    for name, good in ok:
        print("  %-20s %s" % (name, "ok" if good else "FAIL"))
    bad = [n for n, g in ok if not g]
    print("VERDICT: %s%s" % ("PASS" if not bad else "FAIL", "" if not bad else " (" + ", ".join(bad) + ")"))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
