"""qa/tests/clipfix_test.py - Fix clipping: solver, undo, sidecar batch. Offscreen; Linux/Xvfb or Mac VM; NOT a Windows claim."""
import os, sys, tempfile
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_home = tempfile.mkdtemp(); os.environ["HOME"] = _home; os.environ.pop("APPDATA", None)
from darkroom import clipfix, lrrender, persist
lrrender.HIGHLIGHT_PROTECT_DEFAULT = True   # same as the app
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS " + n)
    else: failed += 1; print("  FAIL " + n + " " + str(d))

def photo(w=240, h=160):
    a = np.zeros((h, w, 3), np.float32)
    a[:, :] = 0.45
    a[: h // 4, :] = np.linspace(0.985, 1.0, w)[None, :, None]      # bright sky, near white but not hard 255 everywhere
    a[3 * h // 4:, :] = np.linspace(0.004, 0.02, w)[None, :, None]   # deep shadow
    return Image.fromarray((a * 255 + 0.5).astype(np.uint8))

img = photo()
b0, c0 = clipfix.measure(lrrender.render(img, {}))
check("test photo starts with clipping on both sides", b0 > 0.05 and c0 > 0.05, (b0, c0))
r = clipfix.solve(img, {})
check("blown highlights drop below 1%", r["after"][0] < 0.01, r["after"])
check("crushed shadows drop below 1%", r["after"][1] < 0.01, r["after"])
check("only the 5 tonal keys may move", set(r["changes"]) <= {"Highlights2012", "Whites2012", "Exposure2012", "Shadows2012", "Blacks2012"}, r["changes"])
check("highlights went down and shadows went up", r["changes"].get("Highlights2012", 0) < 0 and (r["changes"].get("Shadows2012", 0) > 0 or r["changes"].get("Blacks2012", 0) > 0), r["changes"])
check("exposure move stays small", abs(r["changes"].get("Exposure2012", 0)) <= 0.6)
b1, c1 = clipfix.measure(lrrender.render(img, dict(r["changes"])))
check("re-measure on the same render path agrees", abs(b1 - r["after"][0]) < 0.01 and abs(c1 - r["after"][1]) < 0.01, (b1, c1))
flat = Image.fromarray(np.full((80, 80, 3), 120, np.uint8))
rf = clipfix.solve(flat, {"Contrast2012": 10.0})
check("a photo with no clipping changes nothing", rf["changes"] == {}, rf)
keep = clipfix.solve(img, {"Vibrance": 30.0, "Highlights2012": -10.0})
check("other keys are not returned, existing slider value is the start", "Vibrance" not in keep["changes"] and keep["changes"].get("Highlights2012", -10) <= -10, keep["changes"])
white = Image.fromarray(np.full((80, 80, 3), 255, np.uint8))
rw = clipfix.solve(white, {})
check("pure white file: honest 'limited', no crash", "hi" in rw["limited"] or rw["after"][0] <= 0.002, rw)

# batch through sidecars
tmp = tempfile.mkdtemp(); paths = []
for i in range(3):
    p = os.path.join(tmp, "b%d.png" % i); (photo() if i != 1 else flat).save(p); paths.append(p)
persist.save(paths[0], {"Vibrance": 25.0}, {}, [("Import", {}, {})], None, (240, 160), history_keys=[("hist_import", ())], local={})
res = clipfix.fix_paths(paths + [os.path.join(tmp, "missing.png")], lambda p: Image.open(p), "Fix clipping")
check("3 photos done, missing file skipped", len(res["done"]) == 3 and len(res["skipped"]) == 1, (len(res["done"]), res["skipped"]))
st0 = persist.probe(paths[0])[1]
check("sidecar 0 has the fix and keeps its own Vibrance", st0["base_settings"].get("Highlights2012", 0) < 0 and st0["base_settings"].get("Vibrance") == 25.0, st0["base_settings"])
check("sidecar 0 history gained a 'Fix clipping' entry after Import", [h.get("label") for h in st0["history"]][-1] == "Fix clipping" and len(st0["history"]) == 2)
st1 = persist.probe(paths[1])[1]
check("photo with no clipping gets no sidecar change", not st1 or "Highlights2012" not in (st1.get("base_settings") or {}))

# GUI: one click, overlay clears, undo restores, batch button
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from darkroom.gui.app import MainWindow
app = QApplication.instance() or QApplication([])
gp = []
for i in range(2):
    q = os.path.join(tmp, "g%d.png" % i); photo().save(q); gp.append(q)
win = MainWindow(); win.open_paths(gp); app.processEvents()
win.open_image(gp[0]); win._switch_module(1); win.view_group.setChecked(True); app.processEvents()
pre = clipfix.measure(lrrender.render(win._preview_source(), win.effective_settings()))
check("GUI photo starts clipped on both sides", pre[0] > 0.02 and pre[1] > 0.05, pre)
win.fix_clip_btn.click()
msg = win.statusBar().currentMessage()
check("button applies, status reports blown/crushed", "Fix clipping" in msg and "->" in msg, msg)
check("result stored for the report", win._fixclip_last["after"][0] < 0.01)
win.clip_cb.setChecked(True); app.processEvents()
check("with the overlay on, the status shows ~0% blown/crushed", "0.0% blown" in win.statusBar().currentMessage() or "0.1% blown" in win.statusBar().currentMessage(), win.statusBar().currentMessage())
win.clip_cb.setChecked(False)
out = win.effective_settings()
b2, c2 = clipfix.measure(lrrender.render(win._preview_source(), out))
check("overlay measured after the click: blown < 1%, crushed < 1%", b2 < 0.01 and c2 < 0.01, (b2, c2))
check("history has 'Fix clipping'", any(h[0] == "Fix clipping" for h in win._history))
win._undo_last(); app.processEvents()
b3, c3 = clipfix.measure(lrrender.render(win._preview_source(), win.effective_settings()))
check("undo brings the clipping back (one step)", b3 > 0.02 and c3 > 0.05, (b3, c3))
win.fix_clip_btn.click(); app.processEvents()
win.library_grid.clearSelection(); win.library_grid.item(0).setSelected(True); win.library_grid.item(1).setSelected(True)
rr = win.lib_fixclip_btn.click() or None
app.processEvents()
check("batch button reports done", "2" in win.statusBar().currentMessage(), win.statusBar().currentMessage())
win.lang = "ar"; win._apply_language() if hasattr(win, "_apply_language") else None
print("%d/%d" % (passed, passed + failed)); sys.exit(1 if failed else 0)
