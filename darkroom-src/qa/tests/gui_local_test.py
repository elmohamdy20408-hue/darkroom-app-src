"""Offscreen GUI test for the R246 local-tools wiring (Linux/Xvfb; not a
Windows or visual-fidelity claim). Exercises: RAW dialog filter, local dock
widgets exist, gradient/brush/spot gestures change the rendered output,
clear restores."""
import os, sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from darkroom.gui.app import MainWindow

app = QApplication.instance() or QApplication([])
passed = failed = 0

def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  PASS {name}")
    else:
        failed += 1
        print(f"  FAIL {name} {detail}")

win = MainWindow()

# --- local dock widgets present ---
for obj in ("localToolGradient", "localToolBrush", "localToolSpot", "localClear"):
    check(f"widget {obj}", win.findChild(type(win.local_clear_btn), obj) is not None)
check("widget localBrushSize", getattr(win, "local_brush_size", None) is not None)
check("widget localSpotMode", getattr(win, "local_spot_mode", None) is not None)

# --- open a synthetic image directly through open_image path ---
yy, xx = np.mgrid[0:240, 0:320]
img = Image.fromarray(np.stack([xx * 255 // 319, yy * 255 // 239, (xx + yy) * 255 // 558], axis=2).astype(np.uint8))
tmp = "/tmp/gui_local_test_img.png"
for _e in (".darkroom.json",):
    try: os.remove(tmp + _e)
    except OSError: pass
img.save(tmp)
win.open_image(tmp)
check("image opened", win.source is not None)

def render_arr():
    win._render()
    qpm = win.canvas._edit
    qimg = qpm.toImage()
    w, h = qimg.width(), qimg.height()
    ptr = qimg.bits()
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape(h, w, 4)[:, :, :3].copy()
    return arr

base = render_arr()

# --- gradient gesture ---
win.local_sliders["LocalExposure2012"].setValue(-15)   # -1.5 stops
win._local_gesture("gradient", ((0.0, 0.0), (1.0, 1.0)))
g = render_arr()
check("gradient gesture recorded", len(win.local_gradients) == 1)
check("gradient changes render", not np.array_equal(base, g))

# --- brush gesture ---
win.local_sliders["LocalSaturation"].setValue(80)
win._local_gesture("brush", [(0.2, 0.2), (0.5, 0.5), (0.8, 0.8)])
b = render_arr()
check("brush gesture recorded", len(win.local_brushes) == 1)
check("brush changes render", not np.array_equal(g, b))

# --- spot gesture (clone mode for deterministic source) ---
win.local_spot_mode.setCurrentIndex(1)
win._local_gesture("spot", (0.5, 0.5))
s = render_arr()
check("spot gesture recorded", len(win.local_spots) == 1)
check("spot src set", "src_x" in win.local_spots[-1])

# --- clear ---
win._local_clear()
c = render_arr()
check("clear empties local edits", not (win.local_gradients or win.local_brushes or win.local_spots))
check("clear restores render", np.array_equal(base, c))

# --- effective_settings carries gradients ---
win._local_gesture("gradient", ((0.1, 0.1), (0.9, 0.9)))
es = win.effective_settings()
check("effective_settings GradientBasedCorrections", "GradientBasedCorrections" in es
      and es["GradientBasedCorrections"][0]["CorrectionMasks"][0]["What"] == "Mask/Gradient")

# --- gradient mask is a real ramp, not a full-image uniform (QA fix 2) ---
import numpy as _np
from darkroom import localmask as _lm
m = _lm.gradient_mask((100, 200), es["GradientBasedCorrections"][0]["CorrectionMasks"][0])
check("gradient.ramp", 0.01 < float(m.mean()) < 0.99 and float(m.std()) > 0.05,
      f"mean {float(m.mean()):.3f} std {float(m.std()):.3f}")
win._local_clear()

# --- single Undo stack covers local edits (QA fix 3) ---
win._local_gesture("gradient", ((0.0, 0.0), (1.0, 1.0)))
check("undo.has_local", len(win.local_gradients) == 1)
win._undo_last()
check("undo.clears_local", not win.local_gradients)

# --- persistence round-trip of local edits (QA fix 3) ---
win._local_gesture("brush", [(0.2, 0.2), (0.6, 0.6), (0.8, 0.4)])
from darkroom import persist as _persist
state = _persist.load(win.source_path)
check("persist.local_saved", state is not None and len((state.get("local") or {}).get("brushes") or []) == 1)
win2 = MainWindow()
win2.source = win.source
win2.source_path = win.source_path
_persist.apply_state(win2, state)
check("persist.local_restored", len(win2.local_brushes) == 1
      and abs(win2.local_brushes[0]["strokes"][0]["points"][1][0] - 0.6) < 1e-6)
win2.close()

# --- preview == export for local extras (QA fix 4) ---
from darkroom import exporter as _exporter
plan = _exporter.ExportPlan(folder="/tmp/gui-local-export", fmt="PNG", include_exif=False)
win._render()
canvas_edit = win.canvas._edit.toImage()
w_, h_ = canvas_edit.width(), canvas_edit.height()
arr_preview = _np.frombuffer(canvas_edit.bits(), dtype=_np.uint8).reshape(h_, w_, 4)
fmt_ = canvas_edit.format()
arr_preview = arr_preview[:, :, [2, 1, 0]] if 'BGR' in str(fmt_) or 'RGB32' in str(fmt_) or 'ARGB' in str(fmt_) else arr_preview[:, :, :3]
receipts = win.export_with_plan(plan, batch=False)
ok = receipts and "error" not in receipts[0]
check("export.no_error", ok, str(receipts[0].get("error")) if receipts else "no receipts")
if ok:
    arr_export = _np.asarray(Image.open(receipts[0]["path"]).convert("RGB"))
    if arr_export.shape[:2] != arr_preview.shape[:2]:
        arr_preview = _np.asarray(Image.fromarray(arr_preview).resize((arr_export.shape[1], arr_export.shape[0])))
    diff = int(_np.abs(arr_export.astype(int) - arr_preview.astype(int)).max())
    check("export.matches_preview", diff <= 2, f"max diff {diff} shapes {arr_export.shape} {arr_preview.shape}")
import shutil as _sh
_sh.rmtree("/tmp/gui-local-export", ignore_errors=True)
for ext in (".darkroom.json",):
    try:
        os.remove(tmp + ext)
    except OSError:
        pass

# --- degenerate gradient (click without drag) is ignored (QA trim fix 2) ---
_n = len(win.local_gradients); _u = len(win._undo)
win._local_gesture("gradient", ((0.5, 0.5), (0.5, 0.5)))
check("gradient.click_ignored", len(win.local_gradients) == _n and len(win._undo) == _u)

# --- heal spot on a smooth gradient region still changes pixels (QA trim fix 3) ---
win._local_clear()
b0 = render_arr()
win.local_spot_mode.setCurrentIndex(0)
win._local_gesture("spot", (0.5, 0.5))
b1 = render_arr()
check("spot.heal_changes_gradient_region", int(np.abs(b0.astype(int) - b1.astype(int)).max()) >= 1)

# --- i18n: Local panel retranslates (QA fix 7) and note states scope (fix 8) ---
en_txt = win.local_clear_btn.text()
win.lang = "ar"; win._apply_lang()
check("i18n.local_clear_ar", win.local_clear_btn.text() != en_txt and win.local_group.title() != "L O C A L")
check("i18n.accessible_stable", win.local_clear_btn.accessibleName() == "Clear local edits")
win.lang = "en"; win._apply_lang()
check("i18n.local_clear_en", win.local_clear_btn.text() == en_txt)
check("note.scope_text", any("exposure and clarity" in w.text() for w, k, _ in win._local_tr if k == "local_note"))

# --- RAW opens through the GUI path (fixture dir optional) ---
import glob
_dngs = sorted(glob.glob("/tmp/rawqa/**/*.dng", recursive=True))
if _dngs:
    win3 = MainWindow()
    win3.open_image(_dngs[0])
    check("raw.gui_open", win3.source is not None and win3.source.width > 100)
    win3.close()

# --- RAW filter includes raw extensions ---
check("rawio is_raw_path", __import__("darkroom.rawio", fromlist=["is_raw_path"]).is_raw_path("x.DNG"))

print(f"gui_local_test: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
