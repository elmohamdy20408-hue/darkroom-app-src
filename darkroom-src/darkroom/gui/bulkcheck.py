"""Headless in-app check of the bundled presets (DARKROOM_BULK_CSV): every preset is applied through MainWindow._apply_preset_row
(the same code path as a click) on one image; one CSV row per preset. A time budget makes the order strided so a short run still
samples every library evenly. Used by the Windows QA flow; not a user feature."""
import csv, math, os, time
import numpy as np


def _arr(im):
    im = im.convert("RGBA") if "A" in im.getbands() else im.convert("RGB")
    return np.asarray(im, dtype=np.float32)


def _nanin(v):
    if isinstance(v, float): return not math.isfinite(v)
    if isinstance(v, dict): return any(_nanin(x) for x in v.values())
    if isinstance(v, (list, tuple)): return any(_nanin(x) for x in v)
    return False


def run(win, image, out_csv, budget_s=0.0, stride_seed=7):
    from PySide6.QtWidgets import QApplication
    win.open_image(image); QApplication.processEvents()
    cap = {}; orig = win.canvas.set_images
    def hook(o, e): cap["o"], cap["e"] = o, e; orig(o, e)
    win.canvas.set_images = hook
    n = len(win._presets); order = list(range(n))
    if budget_s:
        rng = np.random.default_rng(stride_seed); rng.shuffle(order)
    t0 = time.perf_counter(); rows = []
    for i in order:
        if budget_s and time.perf_counter() - t0 > budget_s: break
        name, st = win._presets[i]; r = dict(idx=i, name=name, status="", diff="", mean="", min="", max="", ms="", err="")
        try:
            cap.clear(); win._fast_preview = True; t1 = time.perf_counter()
            win._apply_preset_row(i); r["ms"] = "%.0f" % ((time.perf_counter() - t1) * 1000)
            if "e" not in cap: r["status"] = "FAIL"; r["err"] = "no render"
            else:
                o, e = _arr(cap["o"]), _arr(cap["e"]); ok = o.shape == e.shape
                d = float(np.abs(o - e).mean()) if ok else -1
                r.update(diff="%.3f" % d, mean="%.1f" % e[..., :3].mean(), min="%d" % e[..., :3].min(), max="%d" % e[..., :3].max())
                if not ok: r["status"] = "FAIL"; r["err"] = "shape changed"
                elif _nanin(st): r["status"] = "FAIL"; r["err"] = "NaN/inf in settings"
                elif not np.isfinite(e).all(): r["status"] = "FAIL"; r["err"] = "non-finite pixels"
                elif e[..., :3].std() < 1.0 and o[..., :3].std() >= 1.0: r["status"] = "FAIL"; r["err"] = "flat output"
                elif d < 0.25: r["status"] = "NOOP"; r["err"] = "no pixel change; settings keys=%d" % len(st)
                else: r["status"] = "PASS"
        except Exception as ex:
            r["status"] = "FAIL"; r["err"] = "EXC " + repr(ex)[:150]
        rows.append(r)
        if len(rows) % 25 == 0: QApplication.processEvents()
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["idx"]); w.writeheader(); w.writerows(rows)
    return dict(applied=len(rows), total=n, seconds=round(time.perf_counter() - t0, 1),
                counts={k: sum(1 for r in rows if r["status"] == k) for k in ("PASS", "NOOP", "FAIL")})
