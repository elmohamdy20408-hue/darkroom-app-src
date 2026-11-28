"""Batch 1 offscreen GUI test (Linux/offscreen; NOT Windows or visual-fidelity proof)."""
import os, sys, shutil
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow
from darkroom import persist, exporter

app = QApplication.instance() or QApplication([])
passed = failed = 0
def check(n, c, d=""):
    global passed, failed
    if c: passed += 1; print("  PASS", n)
    else: failed += 1; print("  FAIL", n, d)

rng = np.random.default_rng(5)
h, w = 300, 400
yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
base = 0.5 + 0.12 * np.sin(xx / 15) + 0.06 * np.cos(yy / 21)
tex = rng.normal(0, 0.03, (h, w))
ctex = rng.normal(0, 0.05, (h, w, 3))
rgb = np.stack([base + tex, base * 0.95 + tex, base * 0.9 + tex], -1) + ctex
rgb[145:155, 195:205] = 0.03  # dark blemish
img = Image.fromarray((np.clip(rgb, 0, 1) * 255).astype(np.uint8))
tmp = "/tmp/gui_batch1_img.png"
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
img.save(tmp)
win = MainWindow(); win.open_image(tmp)

def _grab(wn):
    from PySide6.QtGui import QImage
    q = wn.canvas._edit.toImage().convertToFormat(QImage.Format_RGB888)
    W, H = q.width(), q.height()
    return np.frombuffer(q.constBits(), dtype=np.uint8).reshape(H, q.bytesPerLine())[:, :W * 3].reshape(H, W, 3).copy()
def arr():
    win._render()
    return _grab(win)
def setrow(field, v):
    r = win.rows[field]; r.slider.setValue(int(round(v / r.scale))); win._slider_committed(r)

b0 = arr()
for field, val in (("TempShift", 1500), ("Tint", 60), ("Sharpness", 80),
                   ("LuminanceSmoothing", 60), ("ColorNoiseReduction", 60),
                   ("GrainAmount", 60), ("PostCropVignetteAmount", -60)):
    check(f"row exists {field}", field in win.rows)
    setrow(field, val)
    a = arr()
    d = float(np.abs(a.astype(int) - b0.astype(int)).mean())
    check(f"{field} changes render (mean diff {d:.2f})", d > 0.2)
    setrow(field, 0)
    check(f"{field} reset returns to baseline", np.array_equal(arr(), b0))

# WB direction: warmer = more red than blue
setrow("TempShift", 1500); w_ = arr(); setrow("TempShift", 0)
check("warm raises R relative to B", (w_[..., 0].mean() - w_[..., 2].mean()) > (b0[..., 0].mean() - b0[..., 2].mean()) + 3)
# sharpening increases local variance; NR decreases it
v0 = b0.astype(float).std()
setrow("Sharpness", 100); v1 = arr().astype(float).std(); setrow("Sharpness", 0)
setrow("LuminanceSmoothing", 100); v2 = arr().astype(float).std(); setrow("LuminanceSmoothing", 0)
check("sharpen raises std", v1 > v0, f"{v0} {v1}")
check("NR lowers std", v2 < v0, f"{v0} {v2}")

# strong spot heal on GUI path (display coordinates of blemish)
nx, ny = 200 / w, 150 / h
win.local_spot_mode.setCurrentIndex(0)  # heal
win._local_gesture("spot", (nx, ny))
s1 = arr()
reg = (slice(143, 157), slice(193, 207))
before_m = float(b0[reg].astype(float).mean()); after_m = float(s1[reg].astype(float).mean())
check("spot heal brightens blemish by >40 levels", after_m - before_m > 40, f"{before_m} -> {after_m}")
check("spot changes many pixels", int((np.abs(s1.astype(int) - b0.astype(int)).max(-1) > 20).sum()) > 30)
# Clear returns to baseline, pixel-identical
win._local_clear()
check("Clear returns to baseline pixel-identical", np.array_equal(arr(), b0))

# undo / export / relaunch with local edits
setrow("Sharpness", 50)
win._local_gesture("gradient", ((0.0, 0.0), (1.0, 1.0)))
win._local_gesture("spot", (nx, ny))
want = arr()
st = persist.load(tmp)
win2 = MainWindow(); win2.open_image(tmp)
got = arr_w2 = None
win2._render()
got = _grab(win2)
check("relaunch restores sliders+local edits pixel-identical", np.array_equal(got, want))
plan = exporter.ExportPlan(folder="/tmp/gui-b1-export", fmt="PNG", include_exif=False)
rc = win.export_with_plan(plan)
ok = rc and "error" not in rc[0]; check("export ok", ok)
if ok:
    ex = np.asarray(Image.open(rc[0]["path"]).convert("RGB")).astype(int)
    if ex.shape[:2] == want.shape[:2]:
        check("export == preview (<=2)", int(np.abs(ex - want.astype(int)).max()) <= 2, str(int(np.abs(ex - want.astype(int)).max())))
    else:
        check("export same shape as preview", False, f"{ex.shape} {want.shape}")
win._undo_last(); win._undo_last()
check("undo steps back (spot gone or gradient gone)", not np.array_equal(arr(), want))
shutil.rmtree("/tmp/gui-b1-export", ignore_errors=True)

# window-size-aware: 1024x768, right dock reachable via scroll
win.resize(1024, 768); win.show(); app.processEvents()
sc = win._right_scroll
bar = sc.verticalScrollBar()
check("right dock inside window width", win.geometry().width() <= 1024 and sc.width() > 150, f"scroll w {sc.width()}")
bar.setValue(bar.maximum()); app.processEvents()
last = win.rows["PostCropVignetteAmount"]
check("scroll range allows reaching content", bar.maximum() > 0)
sc.ensureWidgetVisible(last); app.processEvents()
tl = last.mapTo(sc.viewport(), last.rect().topLeft())
check("vignette row visible in viewport at 1024x768", 0 <= tl.y() < sc.viewport().height() and tl.x() + 20 <= sc.viewport().width(), f"{tl}")

# ---- QA follow-ups: double-click reset, exact-state undo, Arabic labels ----
from PySide6.QtCore import QEvent
from PySide6.QtGui import QMouseEvent
from PySide6.QtCore import Qt, QPointF
win._local_clear()
for f in list(win.rows):
    win.rows[f].slider.setValue(0)
win._slider_committed(win.rows["Tint"]); win._undo.clear()
win.base_settings = {}; win._sync_sliders_from({})
b1 = arr()
for field, val in (("Sharpness", 90), ("GrainAmount", 70), ("PostCropVignetteAmount", -70), ("TempShift", 1200)):
    r = win.rows[field]
    setrow(field, val)
    check(f"dbl.{field} edited", not np.array_equal(arr(), b1))
    ev = QMouseEvent(QEvent.MouseButtonDblClick, QPointF(5, 5), QPointF(5, 5), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    r.mouseDoubleClickEvent(ev)
    check(f"dbl.{field} double-click reset to 0", r.engine_value() == 0 and r.value.text() == "0")
    check(f"dbl.{field} reset pixel-identical to baseline", np.array_equal(arr(), b1))
# exact-state undo: S0 -> S1 (vignette) -> S2 (grain); undo gives S1 exactly, undo again S0 exactly
win.base_settings = {}; win._sync_sliders_from({}); win._undo.clear()
S0 = arr(); set0 = dict(win.effective_settings())
setrow("PostCropVignetteAmount", -60); S1 = arr(); set1 = dict(win.effective_settings())
setrow("GrainAmount", 60); S2 = arr()
check("undo.S2 differs from S1", not np.array_equal(S1, S2))
win._undo_last()
check("undo -> S1 settings exact", win.effective_settings() == set1)
check("undo -> S1 pixels exact", np.array_equal(arr(), S1))
check("undo -> S1 grain row 0, vignette -60", win.rows["GrainAmount"].engine_value() == 0 and win.rows["PostCropVignetteAmount"].engine_value() == -60)
win._undo_last()
check("undo -> S0 settings exact", win.effective_settings() == set0)
check("undo -> S0 pixels exact", np.array_equal(arr(), S0))
# Arabic labels for the 7 rows
win.lang = "ar"; win._apply_lang(); app.processEvents()
from darkroom.gui.app import UI_STRINGS
for en in ("Temp (K shift)", "Tint", "Sharpening", "Luminance NR", "Color NR", "Grain", "Vignette"):
    row = [r for r in win.rows.values() if (r.name.property("en_label") or "") == en][0]
    check(f"arabic label {en}", row.name.text() == UI_STRINGS[en][1] and any("\u0600" <= ch <= "\u06ff" for ch in row.name.text()), row.name.text())
win.lang = "en"; win._apply_lang()
print(f"{passed} passed, {failed} failed")
for e in (".darkroom.json",):
    try: os.remove(tmp + e)
    except OSError: pass
sys.exit(1 if failed else 0)
