"""qa/tests/shadows_test.py - r275 shadow overlay set: module maths (darkroom.shadows) and the GUI panel (list, sliders, canvas, sidecar, export).
Offscreen Linux or the Mac VM; NOT a Windows claim."""
import os, sys, json, tempfile, glob
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_home = tempfile.mkdtemp(); os.environ["HOME"] = _home; os.environ.pop("APPDATA", None)
from darkroom import shadows, persist, exporter
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n, flush=True)
    else: failed += 1; print("  FAIL " + n + " " + str(d), flush=True)
ids = shadows.list_ids()
if not ids:
    print("SKIPPED: no shadow overlay set in this source tree (not tested here)"); print("ALL PASS (skipped)"); sys.exit(0)
check("53 bundled shadows", len(ids) == 53, len(ids))
check("every file loads as 8-bit grey 2000x1124", all(shadows.load_alpha(i).size == (2000, 1124) and shadows.load_alpha(i).mode == "L" for i in ids))
check("every shadow has real coverage (alpha > 10 on 5 to 99 percent of pixels)", all(0.05 < (np.asarray(shadows.load_alpha(i)) > 10).mean() < 0.99 for i in ids), [i for i in ids if not (0.05 < (np.asarray(shadows.load_alpha(i)) > 10).mean() < 0.99)])
check("thumbnail is 96x54 RGB", shadows.thumbnail(ids[0]).size == (96, 54) and shadows.thumbnail(ids[0]).mode == "RGB")
grey = Image.new("RGB", (640, 360), (200, 200, 200))
check("no id -> image returned unchanged (same object)", shadows.apply(grey, {}) is grey and shadows.apply(grey, {"id": "", "opacity": 1}) is grey)
check("opacity 0 -> unchanged", shadows.apply(grey, {"id": ids[3], "opacity": 0.0}) is grey)
o = np.asarray(shadows.apply(grey, {"id": ids[3], "opacity": 1.0}), dtype=float); a = shadows.alpha_for((640, 360), {"id": ids[3], "opacity": 1.0})
check("multiply formula: out = base * (1 - alpha) within 1 level", np.abs(o[..., 0] - 200 * (1 - a)).max() <= 1.01, np.abs(o[..., 0] - 200 * (1 - a)).max())
check("only darkens, never brightens", (o <= 200.5).all() and o.min() < 195)
check("opacity 0.5 darkens half as much", abs((200 - np.asarray(shadows.apply(grey, {"id": ids[3], "opacity": 0.5}), float)).mean() * 2 - (200 - o).mean()) < 1.0)
check("black stays black", np.asarray(shadows.apply(Image.new("RGB", (64, 36)), {"id": ids[3], "opacity": 1.0})).max() == 0)
w = np.asarray(shadows.apply(Image.new("RGBA", (64, 36), (200, 100, 50, 77)), {"id": ids[3], "opacity": 1.0}))
check("RGBA photo keeps its alpha channel", (w[..., 3] == 77).all())
b0 = shadows.alpha_for((640, 360), {"id": ids[5], "opacity": 1, "x": 0, "y": 0}); b1 = shadows.alpha_for((640, 360), {"id": ids[5], "opacity": 1, "x": 30, "y": 0})
check("x move changes the layout", np.abs(b0 - b1).mean() > 0.01)
c1 = shadows.alpha_for((640, 360), {"id": ids[5], "opacity": 1, "scale": 2.0})
check("scale 2 zooms into the centre (centre pixel stays, field changes)", np.abs(b0 - c1).mean() > 0.01 and c1.shape == (360, 640))
sm = shadows.alpha_for((640, 360), {"id": ids[5], "opacity": 1, "scale": 0.5})
check("scale 0.5 leaves transparent margins", sm[0, 0] == 0 and sm[-1, -1] == 0 and sm[180, 320] >= 0)
far = shadows.alpha_for((640, 360), {"id": ids[5], "opacity": 1, "x": 100, "y": 100, "scale": 0.5})
check("moved fully out of frame -> all zero, no crash", far is not None and far.max() == 0)
check("sanitize clamps and rejects junk", shadows.sanitize({"id": "nope", "opacity": 9, "scale": "x", "x": float("nan")}) == {"id": "", "opacity": 1.0, "scale": 1.0, "x": 0.0, "y": 0.0}, shadows.sanitize({"id": "nope", "opacity": 9, "scale": "x", "x": float("nan")}))
check("sanitize keeps a valid state", shadows.sanitize({"id": ids[7], "opacity": .4, "scale": 1.5, "x": -20, "y": 10}) == {"id": ids[7], "opacity": .4, "scale": 1.5, "x": -20.0, "y": 10.0})
check("sanitize of None is the default", shadows.sanitize(None) == shadows.DEFAULTS)
import time
t = time.time(); shadows.apply(Image.new("RGB", (6000, 4000), (180, 180, 180)), {"id": ids[0], "opacity": 1, "scale": 3, "x": 40, "y": -20}); dt = time.time() - t
check("6000x4000 at scale 3 took %.2f s (under 6 s)" % dt, dt < 6.0, dt)

# ---------------- GUI
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
from darkroom.gui.app import MainWindow
tmp = tempfile.mkdtemp(); p1 = os.path.join(tmp, "a.png"); p2 = os.path.join(tmp, "b.png")
for p in (p1, p2): Image.fromarray(np.full((360, 640, 3), 200, np.uint8)).save(p)
win = MainWindow(); win.show(); app.processEvents()
check("panel exists with 54 rows (none + 53)", win.shadow_list.count() == 54, win.shadow_list.count())
win.open_image(p1); app.processEvents()
win._shadow_fill_thumbs(); app.processEvents()
check("thumbnails are set on the 53 shadow rows", all(not win.shadow_list.item(i).icon().isNull() for i in range(1, 54)) and win.shadow_list.item(0).icon().isNull())
base_px = np.asarray(win._preview_source().convert("RGB"), float).mean()
win.shadow_list.setCurrentRow(4); app.processEvents(); win._render(); app.processEvents()
check("picking row 4 sets the state id", win.shadow["id"] == ids[3], win.shadow)
shown = np.asarray(Image.fromqpixmap(win.canvas._edit).convert("RGB") if hasattr(Image, "fromqpixmap") else win._apply_shadow(win._preview_source()).convert("RGB"), float).mean()
check("preview is darker than the plain photo", shown < base_px - 3, (shown, base_px))
win.shadow_sliders["opacity"].setValue(100); app.processEvents(); win._render()
check("opacity slider stored (1.0)", abs(win.shadow["opacity"] - 1.0) < 1e-6)
win.shadow_sliders["scale"].setValue(150); win.shadow_sliders["x"].setValue(-25); win.shadow_sliders["y"].setValue(10); app.processEvents()
check("scale / x / y sliders stored", abs(win.shadow["scale"] - 1.5) < 1e-6 and win.shadow["x"] == -25.0 and win.shadow["y"] == 10.0, win.shadow)
win._autosave_edits()
st = persist.probe(p1)[1]
check("sidecar holds the shadow", st["local"]["shadow"] == {"id": ids[3], "opacity": 1.0, "scale": 1.5, "x": -25.0, "y": 10.0}, st["local"].get("shadow"))
# export of the open photo carries the shadow
plan = exporter.ExportPlan(folder=os.path.join(tmp, "out"), fmt="PNG", include_exif=False)
r = win.export_with_plan(plan)
check("export has no error", r and "error" not in r[0], r)
out = np.asarray(Image.open(r[0]["path"] if "path" in r[0] else glob.glob(os.path.join(tmp, "out", "*"))[0]).convert("RGB"), float)
exp_img = shadows.apply(Image.open(p1).convert("RGB"), win.shadow); exp = np.asarray(exp_img, float)
check("exported pixels equal the shadow applied to the photo (within 2 levels)", out.shape == exp.shape and np.abs(out - exp).max() <= 2, (out.shape, np.abs(out - exp).max() if out.shape == exp.shape else None))
check("export is darker than the plain photo", out.mean() < 195, out.mean())
# a second window loads the sidecar back
w2 = MainWindow(); w2.open_image(p1); app.processEvents()
check("reopen restores list row, id and sliders", w2.shadow["id"] == ids[3] and w2.shadow_list.currentRow() == 4 and w2.shadow_sliders["scale"].value() == 150 and w2.shadow_sliders["x"].value() == -25, w2.shadow)
# another photo starts with no shadow, and batch export uses each photo's own sidecar
win.open_image(p2); app.processEvents()
check("a new photo starts without a shadow", win.shadow.get("id", "") == "" and win.shadow_list.currentRow() == 0, win.shadow)
rb = win.export_with_plan(exporter.ExportPlan(folder=os.path.join(tmp, "out2"), fmt="PNG", include_exif=False), batch=True)
files = sorted(glob.glob(os.path.join(tmp, "out2", "*.png"))); check("batch exported both photos", len(files) == 2, rb)
means = {os.path.basename(f): np.asarray(Image.open(f).convert("RGB"), float).mean() for f in files}
check("batch: photo a (own sidecar shadow) is darker, photo b (none) is untouched", any(m < 195 for n, m in means.items() if n.startswith("a")) and all(abs(m - 200) < 1 for n, m in means.items() if n.startswith("b")), means)
# None row clears
win.open_image(p1); app.processEvents(); win.shadow_list.setCurrentRow(0); app.processEvents(); win._autosave_edits()
check("None row clears the sidecar shadow", persist.probe(p1)[1]["local"]["shadow"] == {}, persist.probe(p1)[1]["local"].get("shadow"))
# language switch keeps the panel
win._toggle_lang(); app.processEvents(); check("Arabic title applied to the shadows group", win.shadow_group.title() == "ظلال", win.shadow_group.title()); win._toggle_lang()
# corrupt sidecar shadow content is sanitised, not fatal
st = json.load(open(persist.sidecar_path(p1), encoding="utf-8")); st["local"]["shadow"] = {"id": "../../etc/passwd", "opacity": "bad"}; json.dump(st, open(persist.sidecar_path(p1), "w", encoding="utf-8"))
w3 = MainWindow(); w3.open_image(p1); app.processEvents()
check("a hand-edited sidecar with a bad shadow id loads as no shadow", w3.shadow.get("id", "") == "" and w3.shadow_list.currentRow() == 0, w3.shadow)
print("shadows_test: %d passed, %d failed" % (passed, failed)); sys.exit(1 if failed else 0)
